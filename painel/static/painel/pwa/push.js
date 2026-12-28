(() => {
    "use strict";
    const root = document.querySelector("[data-louvor-push]");
    if (!root) return;
    const enable = root.querySelector("[data-push-enable]");
    const disable = root.querySelector("[data-push-disable]");
    const status = root.querySelector("[data-push-status]");
    const csrf = root.querySelector("[name=csrfmiddlewaretoken]").value;
    const message = text => { status.textContent = text; };
    const showEnabled = value => { enable.hidden = value; disable.hidden = !value; };
    const supported = window.isSecureContext && "Notification" in window && "serviceWorker" in navigator && "PushManager" in window;
    if (!supported) {
        message("Neste navegador o push não está disponível. No iPhone, instale o app na Tela de Início e abra pelo ícone (iOS 16.4 ou superior).");
        return;
    }
    const base64 = root.dataset.publicKey.replace(/-/g, "+").replace(/_/g, "/");
    const key = Uint8Array.from(atob(base64 + "=".repeat((4-base64.length%4)%4)), c=>c.charCodeAt(0));
    let registration;
    const send = async data => {
        const res = await fetch(root.dataset.url, {method:"POST", credentials:"same-origin", cache:"no-store",
            headers:{"Content-Type":"application/json", "X-CSRFToken":csrf}, body:JSON.stringify(data)});
        let result;
        try { result = await res.json(); } catch (_) { throw Error("Não foi possível verificar a inscrição. Atualize a página."); }
        if (!res.ok || !result.ok) throw Error(result.message || "Não foi possível concluir a operação.");
        return result;
    };
    function ready() {
        return Promise.race([navigator.serviceWorker.ready, new Promise((_,reject)=>setTimeout(()=>reject(Error("Atualize a página para preparar o aplicativo.")), 12000))]);
    }
    async function refresh() {
        registration = await ready();
        const sub = await registration.pushManager.getSubscription();
        if (sub) {
            const result = await send({action:"status", endpoint:sub.endpoint});
            showEnabled(result.enabled);
            message(result.enabled ? "Notificações ativadas neste aparelho." : "Toque em Ativar para associar este aparelho à sua conta.");
        } else {
            showEnabled(false);
            message(Notification.permission === "denied" ? "Permissão bloqueada. Libere as notificações nas configurações do navegador." : "Notificações desativadas neste aparelho.");
        }
        enable.disabled = Notification.permission === "denied";
    }
    enable.addEventListener("click", async () => {
        const finish = window.louvorFeedback?.begin(enable, root, null, true);
        if (finish === null) return;
        enable.disabled = true;
        try {
            // Request permission directly within the user's click (required on iOS).
            const permission = await Notification.requestPermission();
            if (permission !== "granted") throw Error("Permissão não concedida. Confira as configurações do aparelho.");
            registration = registration || await ready();
            let sub = await registration.pushManager.getSubscription();
            if (sub && sub.options.applicationServerKey) {
                const previous = new Uint8Array(sub.options.applicationServerKey);
                if (previous.length !== key.length || previous.some((v,i)=>v!==key[i])) {
                    // Remove the old subscription before using a different application key.
                    await send({action:"disable", endpoint:sub.endpoint});
                    await sub.unsubscribe();
                    sub = null;
                }
            }
            if (!sub) sub = await registration.pushManager.subscribe({userVisibleOnly:true, applicationServerKey:key});
            await send({action:"enable", subscription:sub.toJSON()});
            showEnabled(true);
            message("Notificações ativadas neste aparelho.");
        } catch (err) { message(err.message || "Não foi possível ativar as notificações."); }
        finally {
            finish?.();
            enable.disabled = Notification.permission === "denied";
        }
    });
    disable.addEventListener("click", async () => {
        const finish = window.louvorFeedback?.begin(disable, root, null, true);
        if (finish === null) return;
        disable.disabled = true;
        try {
            const sub = await registration.pushManager.getSubscription();
            if (sub) {
                await send({action:"disable", endpoint:sub.endpoint});
                await sub.unsubscribe();
            }
            showEnabled(false);
            message("Notificações desativadas neste aparelho.");
        } catch (err) { message(err.message || "Não foi possível desativar as notificações."); }
        finally {
            finish?.();
            disable.disabled = false;
        }
    });
    refresh().catch(err=>message(err.message || "Não foi possível preparar as notificações."));
})();
