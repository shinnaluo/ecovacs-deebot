/*
 * Ecovacs Deebot — more-info layout fix for the vacuum dialog.
 *
 * Home Assistant draws the vacuum header as a 36px state line, immediately
 * followed by the "last changed" line, with the battery absolutely positioned
 * on that line's right edge. Two things break there:
 *
 *   1. The state line uses `line-height: 1.2`. A full-width CJK glyph fills
 *      that box completely, so in Chinese the state ("已停靠") runs into the
 *      relative time under it ("26分钟前").
 *   2. The battery is pinned to the right edge of the same line without
 *      reserving room for it, so on some dialog widths it lands on top of
 *      the time instead.
 *
 * This module adds one stylesheet to `ha-more-info-state-header`'s shadow
 * root, and only when that header lives inside `more-info-vacuum`. Nothing
 * else is touched: other more-info dialogs keep their stock layout, and if
 * Home Assistant renames these tags the patch simply stops matching instead
 * of failing loudly.
 */

const HOST_TAG = "ha-more-info-state-header";
const DIALOG_TAG = "more-info-vacuum";

const FIX_CSS = `
  .state {
    line-height: 1.5 !important;
  }
  ::slotted([slot="after-time"]) {
    position: static !important;
    inset: auto !important;
    transform: none !important;
    margin-inline-start: 8px !important;
  }
`;

/** Parent element, crossing shadow boundaries on the way up. */
const parentOf = (node) => {
  if (node.parentElement) return node.parentElement;
  const parent = node.parentNode;
  return parent && parent.host ? parent.host : null;
};

const insideVacuumDialog = (element) => {
  let node = parentOf(element);
  while (node) {
    if (node.localName === DIALOG_TAG) return true;
    node = parentOf(node);
  }
  return false;
};

/*
 * One parsed stylesheet for every dialog. `adoptedStyleSheets` accepts the
 * same sheet in many shadow roots, so sharing it means the CSS is parsed once
 * per page instead of once per dialog that opens.
 */
let sharedSheet;

const adoptableSheet = () => {
  if (sharedSheet === undefined) {
    try {
      sharedSheet = new CSSStyleSheet();
      sharedSheet.replaceSync(FIX_CSS);
    } catch (err) {
      // Constructable stylesheets unsupported: mark it and fall back to <style>.
      sharedSheet = null;
    }
  }
  return sharedSheet;
};

const inject = (root) => {
  if (root.__ecovacsDeebotLayoutFix) return;
  root.__ecovacsDeebotLayoutFix = true;

  if (adoptableSheet()) {
    root.adoptedStyleSheets = [...root.adoptedStyleSheets, sharedSheet];
    return;
  }

  const style = document.createElement("style");
  style.textContent = FIX_CSS;
  root.appendChild(style);

  // Lit clears the shadow root on its first render; put the node back if so.
  const host = root.host;
  if (host && host.updateComplete) {
    host.updateComplete.then(() => {
      if (!root.contains(style)) root.appendChild(style);
    });
  }
};

const patch = (element) => {
  if (!insideVacuumDialog(element)) return;
  const root = element.shadowRoot;
  if (root) inject(root);
};

const hook = (cls) => {
  if (!cls || cls.__ecovacsDeebotHooked) return;
  cls.__ecovacsDeebotHooked = true;

  const original = cls.prototype.connectedCallback;
  cls.prototype.connectedCallback = function hookedConnectedCallback(...args) {
    const result = original ? original.apply(this, args) : undefined;
    try {
      patch(this);
    } catch (err) {
      // A dialog that misses the fix is still a working dialog.
    }
    return result;
  };
};

const defined = customElements.get(HOST_TAG);
if (defined) hook(defined);
else customElements.whenDefined(HOST_TAG).then(hook);
