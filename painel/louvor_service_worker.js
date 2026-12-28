/* Louvor APP PWA v1: no Cache Storage, no offline personal data, no queued writes. */
"use strict";
self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

const publicNavigation = new Set([
    "/", "/login/", "/agenda/", "/agenda/calendario/", "/minhas-escalas/",
    "/notificacoes/", "/mural/", "/musicas/", "/minha-disponibilidade/", "/minha-conta/",
    "/equipes/", "/integrantes/", "/igrejas/", "/funcoes/"
]);
const offlinePage = `<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#0f172a"><title>Louvor APP - Sem conexão</title><style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;background:#0f172a;color:#f8fafc;font:16px/1.6 system-ui,sans-serif}main{max-width:420px;text-align:center;background:#1e293b;padding:32px 24px;border:1px solid #334155;border-radius:20px}h1{font-size:1.5rem;margin:.75rem 0}p{color:#cbd5e1}a{display:inline-block;background:#4f46e5;color:#fff;border-radius:12px;text-decoration:none;font-weight:600;padding:12px 20px;margin-top:10px}a:focus-visible{outline:3px solid #a5b4fc;outline-offset:3px}svg{width:48px;height:48px;color:#a5b4fc}
@media(prefers-color-scheme:light){body{background:#f1f5f9;color:#0f172a}main{background:white;border-color:#cbd5e1}p{color:#475569}svg{color:#4f46e5}}
</style></head><body><main><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M9 18V5l12-2v13M9 8l12-2"/><ellipse cx="6" cy="18" rx="3" ry="2"/><ellipse cx="18" cy="16" rx="3" ry="2"/></svg><h1>Estamos sem conexão</h1><p>O Louvor APP precisa de internet para consultar e atualizar suas informações. Verifique a conexão e tente novamente.</p><a href="/">Voltar ao início</a></main></body></html>`;

self.addEventListener("fetch", event => {
    const request = event.request;
    if (request.method !== "GET" || request.mode !== "navigate") return;
    const url = new URL(request.url);
    // Only regular app navigation. Do not handle admin, invitations, password resets,
    // POST requests, media, or other endpoints. Let Django/browser handle them normally.
    if (url.origin !== self.location.origin || !publicNavigation.has(url.pathname)) return;
    event.respondWith(fetch(request).catch(() => new Response(offlinePage, {
        status: 503,
        headers: {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'", "Referrer-Policy": "no-referrer"}
    })));
});

// Web Push: generic notifications only, no private information or cached pages.
self.addEventListener("push", event => {
    let payload = {};
    try { payload = event.data ? event.data.json() : {}; } catch (_) {}
    if (!payload || typeof payload !== "object") payload = {};
    const body = typeof payload.body === "string" ? payload.body.slice(0, 240) : "Você tem novos avisos no Louvor APP.";
    const titles = new Set(["Notificações ativadas", "Novos avisos e lembrete", "Lembrete de compromisso", "Novos avisos", "Atualização importante no Louvor APP", "Você foi escalado no Louvor APP", "Novos avisos e lembretes", "Repertório atualizado", "Programação alterada", "Escala alterada", "Escala recusada", "Substituição de escala", "Novo comunicado"]);
    // Devices can still receive a queued message from the previous sender.
    const requested = payload.title === "Nova escala" ? "Você foi escalado no Louvor APP" : payload.title;
    const title = titles.has(requested) ? requested : (payload.kind === "test" ? "Notificações ativadas" : "Atualização importante no Louvor APP");
    event.waitUntil(self.registration.showNotification(title, {
        body, tag: payload.kind === "test" ? "louvor-test" : "louvor-updates",
        icon: "/static/painel/pwa/icon-192.png", badge: "/static/painel/pwa/icon-192.png"
    }));
});
self.addEventListener("notificationclick", event => {
    event.notification.close();
    const target = new URL("/notificacoes/", self.location.origin).href;
    event.waitUntil((async () => {
        const windows = await self.clients.matchAll({type: "window", includeUncontrolled: true});
        const existing = windows.find(client => client.url === target);
        if (existing && "focus" in existing) return existing.focus();
        return self.clients.openWindow(target);
    })());
});
