const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

for (const kind of ['BubbaSeedControl', 'BubbaKSampler']) {
    test(`${kind} manual seed updates once, fixes generation control, and respects autoqueue`, async () => {
        let extension;
        let queued = 0;
        let autoqueue = false;
        const app = { canvas: {}, registerExtension(value) { extension = value; }, queuePrompt() { queued++; } };
        const context = vm.createContext({ window: { comfyAPI: { app: { app } } }, console,
            localStorage: { getItem() { return String(autoqueue); } },
            crypto: { getRandomValues(parts) { parts.fill(42); } },
        });
        const source = fs.readFileSync(path.join(__dirname, '../web/comfyui/sampler_seed_button.js'), 'utf8');
        vm.runInContext(source.replace(/export\s*\{[^}]+\};/, 'installSamplerSeedButton();'), context);
        class Node {
            constructor() {
                this.widgets = [{ name: 'seed', value: 42, options: { min: 0, max: 100 } },
                    { name: 'control_after_generate', value: 'randomize' }];
                for (const widget of this.widgets) {
                    widget.setValue = (value, options) => {
                        assert.equal(options.node, this);
                        assert.equal(options.canvas, app.canvas);
                        widget.value = value;
                    };
                }
            }
            addWidget(type, name, value, callback, options) { this.widgets.push({ type, name, value, callback, options }); }
        }
        extension.beforeRegisterNodeDef(Node, { name: kind });
        const node = new Node();
        node.onNodeCreated();
        node.onNodeCreated();
        const buttons = node.widgets.filter(widget => widget.name === 'Manual Random Seed');
        assert.equal(buttons.length, 1);
        assert.equal(buttons[0].options.serialize, false);
        await buttons[0].callback();
        assert.notEqual(node.widgets[0].value, 42);
        assert.ok(node.widgets[0].value >= 0 && node.widgets[0].value <= 100);
        assert.equal(node.widgets[1].value, 'fixed');
        assert.equal(queued, 0);
        autoqueue = true;
        await buttons[0].callback();
        assert.equal(queued, 1);
    });
}
