const CIVITAI_DOMAIN_KEY = "bubba.Civitai.Domain";
const CIVITAI_DOMAIN_KEEP = "keep";

function getWidgetValue(node, widgetName) {
	return node?.widgets?.find((widget) => widget?.name === widgetName)?.value;
}

function normalizeSlashes(value) {
	return String(value || "").replace(/\\/g, "/").trim();
}

function getPreferredCivitaiDomain() {
	return String(localStorage.getItem(CIVITAI_DOMAIN_KEY) || CIVITAI_DOMAIN_KEEP).trim() || CIVITAI_DOMAIN_KEEP;
}

function rewriteCivitaiUrl(url) {
	const rawUrl = String(url || "").trim();
	if (!rawUrl) {
		return null;
	}

	const preferredDomain = getPreferredCivitaiDomain();
	if (preferredDomain === CIVITAI_DOMAIN_KEEP) {
		return rawUrl;
	}

	try {
		const parsed = new URL(rawUrl);
		parsed.host = preferredDomain;
		parsed.protocol = "https:";
		return parsed.toString();
	} catch {
		return rawUrl;
	}
}

function basenameWithoutExtension(value) {
	const normalized = normalizeSlashes(value);
	if (!normalized) {
		return "";
	}
	const leaf = normalized.split("/").pop() || normalized;
	const dotIndex = leaf.lastIndexOf(".");
	return dotIndex > 0 ? leaf.slice(0, dotIndex) : leaf;
}

function createQuickSection({
	title,
	values,
	entryByValue,
	headerClass,
	createItem,
}) {
	if (!Array.isArray(values) || !values.length) {
		return null;
	}

	const fragment = document.createDocumentFragment();
	const header = document.createElement("div");
	header.className = `litemenu-entry ${headerClass}`;
	header.textContent = title;
	fragment.appendChild(header);

	for (const value of values) {
		const sourceEntry = entryByValue.get(value);
		if (!sourceEntry) {
			continue;
		}
		const quickItem = createItem(value, sourceEntry);
		if (quickItem) {
			fragment.appendChild(quickItem);
		}
	}

	return fragment;
}

function setupKeyboardNavigation(menu, {
	boundDatasetKey,
	headerClass,
	skipClassNames = [],
	focusClass,
	selectedSelector,
	folderClass,
	folderArrowSelector,
	folderCollapsedGlyph = "▶",
	folderExpandedGlyph = "▼",
}) {
	if (!menu || menu.dataset?.[boundDatasetKey] === "1") {
		return;
	}
	menu.dataset[boundDatasetKey] = "1";

	const selectableEntries = () => Array.from(menu.querySelectorAll(".litemenu-entry"))
		.filter((entry) => !entry.classList.contains(headerClass))
		.filter((entry) => !skipClassNames.some((className) => entry.classList.contains(className)))
		.filter((entry) => entry.offsetParent !== null);

	let focusedEntry = null;
	const setFocusedEntry = (entry) => {
		if (focusedEntry && focusedEntry !== entry) {
			focusedEntry.classList.remove(focusClass);
		}
		focusedEntry = entry || null;
		if (focusedEntry) {
			focusedEntry.classList.add(focusClass);
			if (typeof focusedEntry.scrollIntoView === "function") {
				focusedEntry.scrollIntoView({ block: "nearest" });
			}
		}
	};

	const chooseInitialFocus = () => {
		const preferred = menu.querySelector(selectedSelector);
		if (preferred) {
			setFocusedEntry(preferred);
			return;
		}
		const list = selectableEntries();
		if (list.length) {
			setFocusedEntry(list[0]);
		}
	};

	const keyHandler = (event) => {
		const list = selectableEntries();
		if (!list.length) {
			return;
		}
		if (!focusedEntry || !list.includes(focusedEntry)) {
			setFocusedEntry(list[0]);
		}

		const currentIndex = Math.max(0, list.indexOf(focusedEntry));
		if (event.key === "ArrowDown") {
			event.preventDefault();
			setFocusedEntry(list[(currentIndex + 1) % list.length]);
			return;
		}
		if (event.key === "ArrowUp") {
			event.preventDefault();
			setFocusedEntry(list[(currentIndex - 1 + list.length) % list.length]);
			return;
		}
		if (event.key === "Enter") {
			event.preventDefault();
			focusedEntry?.click();
			return;
		}
		if (event.key === "ArrowRight" && focusedEntry?.classList?.contains(folderClass)) {
			event.preventDefault();
			const arrow = focusedEntry.querySelector(folderArrowSelector);
			if (arrow?.textContent === folderCollapsedGlyph) {
				focusedEntry.click();
			}
			return;
		}
		if (event.key === "ArrowLeft" && focusedEntry?.classList?.contains(folderClass)) {
			event.preventDefault();
			const arrow = focusedEntry.querySelector(folderArrowSelector);
			if (arrow?.textContent === folderExpandedGlyph) {
				focusedEntry.click();
			}
		}
	};

	menu.addEventListener("keydown", keyHandler, true);
	const filterInput = menu.querySelector(".comfy-context-menu-filter");
	if (filterInput) {
		filterInput.addEventListener("keydown", keyHandler, true);
	}
	chooseInitialFocus();
}

function positionMenuNearCursor(menu, app, {
	offset = 10,
	margin = 10,
} = {}) {
	let left = app.canvas.last_mouse[0] - offset;
	let top = app.canvas.last_mouse[1] - offset;

	const bodyRect = document.body.getBoundingClientRect();
	const menuRect = menu.getBoundingClientRect();

	if (bodyRect.width && left > bodyRect.width - menuRect.width - margin) {
		left = bodyRect.width - menuRect.width - margin;
	}
	if (bodyRect.height && top > bodyRect.height - menuRect.height - margin) {
		top = bodyRect.height - menuRect.height - margin;
	}

	menu.style.left = `${left}px`;
	menu.style.top = `${top}px`;
}

function makeHeadingCollapsible({
	headingEntry,
	controlledEntries,
	isCollapsed,
	onToggle,
	chevronSelector,
	expandedGlyph = "▾",
	collapsedClass = "is-collapsed",
}) {
	if (!headingEntry) {
		return;
	}

	const chevron = headingEntry.querySelector(chevronSelector);
	if (chevron) {
		chevron.textContent = expandedGlyph;
	}

	const applyState = (collapsed) => {
		for (const entry of controlledEntries) {
			entry.style.display = collapsed ? "none" : "";
		}
		headingEntry.classList.toggle(collapsedClass, collapsed);
	};

	applyState(isCollapsed);
	headingEntry.removeAttribute("data-value");

	for (const eventName of ["mousedown", "mouseup", "pointerdown", "pointerup"]) {
		headingEntry.addEventListener(eventName, (event) => {
			event.preventDefault();
			event.stopPropagation();
			event.stopImmediatePropagation();
		});
	}

	headingEntry.addEventListener("click", (event) => {
		event.preventDefault();
		event.stopPropagation();
		event.stopImmediatePropagation();
		const nextCollapsed = onToggle();
		applyState(nextCollapsed);
	});
}

function openWidgetMenu(node, app, widget, buildMenu, onClose, trigger) {
	document.querySelectorAll(".bubba-widget-menu").forEach((menu) => menu.dispatchEvent(new Event("bubba-close")));
	const values = typeof widget.options?.values === "function" ? widget.options.values() : widget.options?.values;
	if (!Array.isArray(values)) return;
	const menu = document.createElement("div");
	menu.className = "bubba-widget-menu";
	menu.setAttribute("role", "dialog");
	menu.setAttribute("aria-label", widget.label || widget.name);
	Object.assign(menu.style, { position: "fixed", zIndex: "10000", color: "white", minWidth: "320px", maxWidth: "90vw" });
	const events = new AbortController();
	const close = () => { events.abort(); menu.remove(); onClose?.(); trigger.focus?.(); };
	menu.addEventListener("bubba-close", close, { signal: events.signal });
	const search = document.createElement("input");
	search.className = "comfy-context-menu-filter";
	search.placeholder = "Search";
	search.setAttribute("aria-label", "Search");
	menu.append(search);
	const entries = document.createElement("div");
	menu.append(entries);
	for (const value of values) {
		const entry = document.createElement("div");
		entry.className = "litemenu-entry";
		entry.dataset.value = String(value);
		entry.textContent = String(value);
		entry.setAttribute("role", "option");
		entry.addEventListener("click", (event) => {
			if (typeof widget.setValue === "function") widget.setValue(value, { e: event, node, canvas: app.canvas });
			else { widget.value = value; widget.callback?.(value, app.canvas, node, undefined, event); }
			node.setDirtyCanvas?.(true, true);
			close();
		});
		entries.append(entry);
	}
	document.body.append(menu);
	buildMenu(menu, node, widget);
	const rect = trigger.getBoundingClientRect();
	menu.style.left = `${Math.max(0, Math.min(rect.left, window.innerWidth - menu.offsetWidth))}px`;
	menu.style.top = `${Math.max(0, Math.min(rect.bottom, window.innerHeight - menu.offsetHeight))}px`;
	search.addEventListener("input", () => {
		const query = search.value.toLowerCase();
		for (const entry of entries.querySelectorAll("[data-value]")) {
			entry.style.display = entry.dataset.value.toLowerCase().includes(query) ? "" : "none";
		}
		for (const folder of entries.querySelectorAll(".bubba-ckpt-folder-contents, .bubba-lora-folder-contents")) {
			if (query) folder.style.display = "block";
		}
	});
	document.addEventListener("keydown", (event) => { if (event.key === "Escape") close(); }, { signal: events.signal });
	document.addEventListener("pointerdown", (event) => { if (!menu.contains(event.target)) close(); }, { signal: events.signal });
	search.focus();
}

// Nodes 2.0 uses DOM combos instead of LiteGraph context menus. Keep the same
// selection interaction and existing menu builders without touching Vue state.
function resolveDomCombo(target, app, isTargetNode, isTargetWidget) {
	const anchor = target?.closest?.('[data-capture-wheel="true"]');
	const trigger = target?.closest?.('[role="combobox"]') || anchor?.querySelector('[role="combobox"]');
	if (!trigger || trigger.disabled) return null;
	const nodeElement = trigger.closest('[data-node-id]');
	if (!nodeElement) return null;
	const graph = app.canvas?.graph || app.graph;
	const id = nodeElement.getAttribute('data-node-id');
	const node = graph?.getNodeById(id);
	if (!isTargetNode(node)) return null;
	const label = trigger.getAttribute('aria-label');
	const widget = node.widgets?.find(item => (item.label || item.name) === label && isTargetWidget(node, item));
	return widget ? { node, widget, trigger } : null;
}

function installLiteMenuObserver({
	app,
	isTargetNode,
	isTargetWidget,
	onMenuOpen,
	onMenuClose,
}) {
	let installed = false;

	return function ensureObserver() {
		if (installed) {
			return;
		}
		installed = true;
		const handleCombo = (event) => {
			if (event.type === "pointerdown" && event.button !== 0) return;
			if (event.type === "keydown" && !["Enter", " ", "ArrowDown"].includes(event.key)) return;
			const match = resolveDomCombo(event.target, app, isTargetNode, isTargetWidget);
			if (!match) return;
			event.preventDefault();
			event.stopImmediatePropagation();
			if (event.type === "pointerdown") return;
			openWidgetMenu(match.node, app, match.widget,
				(menu, node, widget) => onMenuOpen(menu, node, widget), onMenuClose, match.trigger);
		};
		for (const type of ["pointerdown", "click", "keydown"]) document.addEventListener(type, handleCombo, true);

		const observer = new MutationObserver((mutations) => {
			const node = app.canvas.current_node;
			if (!isTargetNode(node)) {
				return;
			}

			for (const mutation of mutations) {
				for (const removed of mutation.removedNodes) {
					if (removed.classList?.contains("litecontextmenu")) {
						onMenuClose?.(removed, node);
					}
				}
				for (const added of mutation.addedNodes) {
					if (!added.classList?.contains("litecontextmenu")) {
						continue;
					}

					const widget = app.canvas.getWidgetAtCursor();
					if (!isTargetWidget(node, widget)) {
						continue;
					}

					requestAnimationFrame(() => {
						if (!added.querySelector(".comfy-context-menu-filter")) {
							return;
						}
						onMenuOpen(added, node, widget);
					});
					return;
				}
			}
		});

		observer.observe(document.body, { childList: true, subtree: false });
	};
}

export {
	resolveDomCombo,
	basenameWithoutExtension,
	CIVITAI_DOMAIN_KEEP,
	CIVITAI_DOMAIN_KEY,
	createQuickSection,
	getWidgetValue,
	getPreferredCivitaiDomain,
	installLiteMenuObserver,
	makeHeadingCollapsible,
	normalizeSlashes,
	positionMenuNearCursor,
	rewriteCivitaiUrl,
	setupKeyboardNavigation,
};
