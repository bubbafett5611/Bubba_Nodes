const { app } = window.comfyAPI.app;
const { api } = window.comfyAPI.api;

const EXTENSION_NAME = "bubba.SimplePromptSweep";
const TARGET_NODE_CLASS = "BubbaSimplePromptBuilder";
const MODE_WIDGET = "expansion_mode";
const SWEEP_INDEX_WIDGET = "sweep_index";
const QUEUE_WIDGET = "queue_next_until_done";
const CONFIRM_WIDGET = "show_sweep_confirmation";
const SWEEP_MODE = "Try all combinations";

const approvedSweeps = new Set();
const pendingSweeps = new Map();
let queueInFlight = false;
let executionHooksInstalled = false;

function firstValue(value) {
	if (Array.isArray(value)) {
		return firstValue(value[0]);
	}
	return value;
}

function normalizeSweepPayload(output) {
	const payload = firstValue(output?.bubba_sweep);
	if (!payload || typeof payload !== "object") {
		return null;
	}
	return {
		enabled: !!payload.enabled,
		queueNext: !!payload.queue_next_until_done,
		showConfirmation: !!payload.show_confirmation,
		index: Number.parseInt(String(payload.index ?? 0), 10) || 0,
		count: Math.max(1, Number.parseInt(String(payload.count ?? 1), 10) || 1),
		done: !!payload.done,
		positiveCount: Math.max(1, Number.parseInt(String(payload.positive_count ?? 1), 10) || 1),
		negativeCount: Math.max(1, Number.parseInt(String(payload.negative_count ?? 1), 10) || 1),
		positivePrompt: String(payload.positive_prompt || ""),
		negativePrompt: String(payload.negative_prompt || ""),
	};
}

function widgetByName(node, name) {
	return Array.isArray(node?.widgets) ? node.widgets.find((widget) => widget?.name === name) : null;
}

function widgetValue(node, name) {
	return widgetByName(node, name)?.value;
}

function setWidgetValue(node, name, value) {
	const widget = widgetByName(node, name);
	if (!widget) {
		return false;
	}
	if (typeof widget.setValue === "function") {
		try {
			widget.setValue(value);
		} catch {
			widget.value = value;
		}
	} else {
		widget.value = value;
	}
	if (typeof widget.callback === "function") {
		try {
			widget.callback(value, app, node);
		} catch {
			try {
				widget.callback(value, app);
			} catch {
				// Ignore callback shape differences between ComfyUI builds.
			}
		}
	}
	node?.setDirtyCanvas?.(true, true);
	app?.graph?.setDirtyCanvas?.(true, true);
	return true;
}

function promptPreview(text) {
	const normalized = String(text || "").replace(/\s+/g, " ").trim();
	if (normalized.length <= 160) {
		return normalized;
	}
	return `${normalized.slice(0, 157).trim()}...`;
}

function sweepSignature(node, sweep) {
	const positive = String(widgetValue(node, "positive") || "");
	const negative = String(widgetValue(node, "negative") || "");
	return `${node.id}|${positive}|${negative}|${sweep.count}`;
}

function confirmSweep(node, sweep) {
	if (!sweep.showConfirmation || widgetValue(node, CONFIRM_WIDGET) === false) {
		return true;
	}
	const signature = sweepSignature(node, sweep);
	if (approvedSweeps.has(signature)) {
		return true;
	}
	const message = [
		"Bubba Prompt Sweep",
		"",
		`This prompt has ${sweep.count.toLocaleString()} combination(s).`,
		`Positive combinations: ${sweep.positiveCount.toLocaleString()}`,
		`Negative combinations: ${sweep.negativeCount.toLocaleString()}`,
		`Current index: ${sweep.index}`,
		"",
		"Current positive:",
		promptPreview(sweep.positivePrompt) || "(empty)",
		"",
		"Continue queueing until the sweep is done?",
	].join("\n");
	if (globalThis.confirm(message)) {
		approvedSweeps.add(signature);
		return true;
	}
	return false;
}

async function queuePrompt() {
	if (queueInFlight) {
		return;
	}
	queueInFlight = true;
	try {
		if (typeof app?.queuePrompt === "function") {
			await app.queuePrompt(0);
			return;
		}
		if (typeof app?.queuePromptWithIndex === "function") {
			await app.queuePromptWithIndex(0);
		}
	} finally {
		queueInFlight = false;
	}
}

function findNodeById(nodeId) {
	return app?.graph?._nodes_by_id?.[nodeId] || app?.graph?._nodes?.find((node) => String(node?.id) === String(nodeId)) || null;
}

function finishPendingSweeps() {
	const entries = Array.from(pendingSweeps.entries());
	pendingSweeps.clear();
	for (const [nodeId, pending] of entries) {
		const node = findNodeById(nodeId);
		if (!node) {
			continue;
		}
		if (widgetValue(node, MODE_WIDGET) !== SWEEP_MODE || widgetValue(node, QUEUE_WIDGET) !== true) {
			approvedSweeps.delete(pending.signature);
			continue;
		}
		if (setWidgetValue(node, SWEEP_INDEX_WIDGET, pending.nextIndex)) {
			void queuePrompt();
		}
	}
}

function installExecutionFinishedHooks() {
	if (executionHooksInstalled || !api?.addEventListener) {
		return;
	}
	executionHooksInstalled = true;
	api.addEventListener("execution_success", finishPendingSweeps);
	api.addEventListener("executing", (event) => {
		if (event?.detail?.node === null) {
			finishPendingSweeps();
		}
	});
	api.addEventListener("execution_error", () => pendingSweeps.clear());
	api.addEventListener("execution_interrupted", () => pendingSweeps.clear());
}

function installSimplePromptSweep() {
	app.registerExtension({
		name: EXTENSION_NAME,
		beforeRegisterNodeDef(nodeType, nodeData) {
			if (nodeData?.name !== TARGET_NODE_CLASS) {
				return;
			}

			const originalOnExecuted = nodeType.prototype.onExecuted;
			nodeType.prototype.onExecuted = function onSimplePromptBuilderExecuted(output) {
				if (typeof originalOnExecuted === "function") {
					originalOnExecuted.apply(this, arguments);
				}

				const sweep = normalizeSweepPayload(output);
				if (!sweep?.enabled || sweep.count <= 1) {
					return;
				}
				if (widgetValue(this, MODE_WIDGET) !== SWEEP_MODE || widgetValue(this, QUEUE_WIDGET) !== true || !sweep.queueNext) {
					return;
				}
				if (sweep.done) {
					approvedSweeps.delete(sweepSignature(this, sweep));
					pendingSweeps.delete(this.id);
					return;
				}
				if (!confirmSweep(this, sweep)) {
					return;
				}
				pendingSweeps.set(this.id, {
					nextIndex: sweep.index + 1,
					signature: sweepSignature(this, sweep),
				});
			};
		},
	});
	installExecutionFinishedHooks();
}

export {
	installSimplePromptSweep,
};
