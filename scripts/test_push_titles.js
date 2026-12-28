"use strict";
// Execute the real service worker with a fake notification tray. No network.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const handlers = {};
const tray = [];
const self = {
    addEventListener(type, handler) { handlers[type] = handler; },
    registration: {
        showNotification(title, options) { tray.push({title, ...options}); return Promise.resolve(); }
    }
};
vm.runInNewContext(fs.readFileSync("painel/louvor_service_worker.js", "utf8"), {self});
for (const [payload, expected] of [
    [{title:"Nova escala"}, "Você foi escalado no Louvor APP"],
    [{title:"Você foi escalado no Louvor APP"}, "Você foi escalado no Louvor APP"],
    [{title:"Escala recusada"}, "Escala recusada"],
    [{title:"Novos avisos e lembretes"}, "Novos avisos e lembretes"],
    [{title:"Não autorizado"}, "Atualização importante no Louvor APP"],
    [{kind:"test"}, "Notificações ativadas"]
]) {
    handlers.push({data: {json: () => payload}, waitUntil() {}});
    assert.equal(tray.length, 1);
    const notice = tray.pop();
    assert.equal(notice.title, expected);
    assert.equal(notice.tag, payload.kind === "test" ? "louvor-test" : "louvor-updates");
}
console.log("Push titles OK (6 cases)");
