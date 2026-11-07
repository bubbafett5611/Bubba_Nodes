const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

test('Immich buttons upload and clear the latest capture and restore after errors', async () => {
    const calls = [];
    const toasts = [];
    let extension;
    let fail = false;
    const app = {
        registerExtension(value) { extension = value; },
        extensionManager: { toast: { add(value) { toasts.push(value); } } },
    };
    const context = vm.createContext({
        window: { comfyAPI: { app: { app } } }, console,
        fetch: async (url, options) => {
            calls.push([url, JSON.parse(options.body)]);
            return { ok: !fail, json: async () => fail ? { error: 'offline' } : { image_count: 2, status: 'cleared' } };
        },
    });
    const source = fs.readFileSync(path.join(__dirname, '../web/comfyui/immich_upload_node.js'), 'utf8');
    vm.runInContext(source.replace('export { installImmichUploadNode };', 'installImmichUploadNode();'), context);
    class Node {
        constructor() { this.id = 42; this.widgets = []; }
        addWidget(type, name, value, callback) { this.widgets.push({ type, name, callback }); }
    }
    extension.beforeRegisterNodeDef(Node, { name: 'BubbaImmichUpload' });
    const node = new Node();
    node.onNodeCreated();
    await node.widgets[0].callback();
    assert.deepEqual(calls[0], ['/bubba/immich/send-staged', { staging_id: '42' }]);
    assert.equal(node.widgets[0].disabled, false);
    fail = true;
    await node.widgets[0].callback();
    assert.equal(toasts.at(-1).severity, 'error');
    assert.equal(node.widgets[0].disabled, false);
    fail = false;
    await node.widgets[1].callback();
    assert.equal(calls.at(-1)[0], '/bubba/immich/clear-staged');
    node.onExecuted({ immich_status: ['sent'], immich_info: ['Uploaded 2 images'] });
    assert.equal(toasts.at(-1).severity, 'success');
    node.onExecuted({ immich_status: ['staged'], immich_staging_id: ['12:42'] });
    await node.widgets[0].callback();
    assert.deepEqual(calls.at(-1), ['/bubba/immich/send-staged', { staging_id: '12:42' }]);
});
