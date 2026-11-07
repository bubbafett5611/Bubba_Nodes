const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

function setup(kind, name) {
    const listeners = {};
    const opened = [];
    const widget = { name, value: 'old' };
    const node = { comfyClass: kind, widgets: [widget] };
    const nodeElement = { getAttribute: () => '7' };
    const trigger = {
        disabled: false,
        getAttribute: () => name,
        closest: selector => selector === '[data-node-id]' ? nodeElement : trigger,
    };
    const app = { canvas: { graph: { getNodeById(id) { assert.equal(id, '7'); return node; } } } };
    const context = vm.createContext({ opened, app,
        document: { body: {}, addEventListener(type, handler, capture) {
            assert.equal(capture, true); listeners[type] = handler;
        } },
        MutationObserver: class { observe() {} },
    });
    const source = fs.readFileSync(path.join(__dirname, '../web/comfyui/menu_shared.js'), 'utf8');
    vm.runInContext(source.replace(/export\s*\{[^}]+\};/, ''), context);
    vm.runInContext('openWidgetMenu = (...args) => opened.push(args)', context);
    const install = context.installLiteMenuObserver({ app,
        isTargetNode: candidate => candidate?.comfyClass === kind,
        isTargetWidget: (_node, candidate) => candidate.name === name,
        onMenuOpen() {},
    });
    install();
    install();
    return { context, listeners, opened, node, widget, trigger };
}

for (const [kind, name] of [
    ['BubbaCheckpointLoader', 'ckpt_name'],
    ['BubbaModelCompareLoader', 'model_3'],
    ['BubbaDiffusionModelLoader', 'diffusion_model_name'],
    ['BubbaLoraStack', 'lora_1_name'],
    ['BubbaEmptyLatentBySize', 'size'],
]) {
    test(`${kind}: clicking the selector opens its custom menu without extra widgets`, () => {
        const state = setup(kind, name);
        let prevented = 0;
        const event = { target: state.trigger, button: 0,
            preventDefault() { prevented++; }, stopImmediatePropagation() {} };
        state.listeners.pointerdown({ ...event, type: 'pointerdown' });
        assert.equal(state.opened.length, 0);
        state.listeners.click({ ...event, type: 'click' });
        assert.equal(state.opened.length, 1);
        assert.equal(state.opened[0][0], state.node);
        assert.equal(state.opened[0][2], state.widget);
        assert.equal(prevented, 2);
        assert.equal(state.node.widgets.length, 1);
        state.listeners.keydown({ ...event, type: 'keydown', key: 'Enter' });
        assert.equal(state.opened.length, 2);
        state.listeners.keydown({ ...event, type: 'keydown', key: 'Tab' });
        assert.equal(state.opened.length, 2);
        state.trigger.disabled = true;
        state.listeners.click({ ...event, type: 'click' });
        assert.equal(state.opened.length, 2);
    });
}

test('selector chevron routes to its combo; unrelated controls remain untouched', () => {
    const state = setup('BubbaEmptyLatentBySize', 'size');
    const target = { closest: selector => selector.includes('data-capture-wheel')
        ? { querySelector: () => state.trigger } : null };
    state.listeners.click({ type: 'click', target, preventDefault() {}, stopImmediatePropagation() {} });
    assert.equal(state.opened.length, 1);
    state.listeners.click({ type: 'click', target: { closest: () => null },
        preventDefault() { assert.fail('Unrelated control intercepted'); } });
    assert.equal(state.opened.length, 1);
});

test('model and LoRA extensions no longer create Browse widgets', () => {
    for (const file of ['checkpoint_menu.js', 'lora_menu.js']) {
        const source = fs.readFileSync(path.join(__dirname, '../web/comfyui', file), 'utf8');
        assert.doesNotMatch(source, /addBrowseButtons|addWidget\("button",\s*`?Browse/);
    }
});
