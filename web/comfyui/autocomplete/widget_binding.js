// Bind the same autocomplete engine to canvas widgets and Nodes 2.0 textareas.
export function installPromptWidgetBindings({ app, ComfyWidgets, attach }) {
    const original = ComfyWidgets?.STRING;
    if (!original || original.__bubbaAutoCompletePatched) return;
    const fieldsByNode = new WeakMap();
    const bind = (element, node, field) => {
        if (!element || element.tagName !== "TEXTAREA" || element.readOnly || element.disabled
            || element.dataset.bubbaAutocompleteAttached === "1") return;
        attach(element, field.group, node, field.name);
        element.dataset.bubbaAutocompleteAttached = "1";
    };
    ComfyWidgets.STRING = function (node, name, inputData) {
        const result = original.apply(this, arguments);
        const options = inputData?.[1] || {};
        if (!options.multiline || !node?.comfyClass?.startsWith("Bubba")) return result;
        let fields = fieldsByNode.get(node);
        if (!fields) fieldsByNode.set(node, fields = new Map());
        const config = options["bubba.autocomplete"];
        const field = { name, group: config?.group || name, enabled: config !== false };
        fields.set(name, field);
        if (field.enabled) {
            const element = result?.widget?.inputEl || result?.widget?.element;
            bind(element?.tagName === "TEXTAREA" ? element : element?.querySelector?.("textarea"), node, field);
        }
        return result;
    };
    ComfyWidgets.STRING.__bubbaAutoCompletePatched = true;
    document.addEventListener("focusin", event => {
        const element = event.target;
        if (element?.tagName !== "TEXTAREA") return;
        const container = element.closest('[data-node-id]');
        if (!container) return;
        const graph = app.canvas?.graph || app.graph;
        const node = graph?.getNodeById(container.getAttribute('data-node-id'));
        const fields = fieldsByNode.get(node);
        if (!fields) return;
        const label = element.labels?.[0]?.textContent?.trim() || element.getAttribute('aria-label');
        let field = [...fields.values()].find(item => {
            const widget = node.widgets?.find(widget => widget.name === item.name);
            return (widget?.label || item.name) === label;
        });
        if (!field && !label) {
            // Core may hide field labels. Only use order when every textarea maps
            // one-to-one to a registered multiline STRING field.
            const elements = [...container.querySelectorAll('textarea')];
            if (elements.length === fields.size) field = [...fields.values()][elements.indexOf(element)];
        }
        if (field?.enabled) bind(element, node, field);
    });
}
