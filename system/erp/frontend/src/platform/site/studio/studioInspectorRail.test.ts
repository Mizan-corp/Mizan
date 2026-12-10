// @vitest-environment jsdom
// The studio's inspector rail. A blank canvas was reported on a page with 121 real blocks:
// the page-settings panel was laid into the canvas column, full width, at z-index 2, so the
// editor looked empty on load. Two things pin it now: the layout state the CSS keys off
// follows the panel's own visibility, and the panel's width is bounded in the stylesheet.
import {describe,expect,it} from 'vitest';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {studioLayoutClass} from './NativeStudio';

const css = readFileSync(join(process.cwd(), 'src/platform/site/studio/studio.css'), 'utf8');

function rule(selector: string): string {
  const at = css.indexOf(selector);
  expect(at, `missing rule ${selector}`).toBeGreaterThan(-1);
  return css.slice(at, css.indexOf('}', at));
}

describe('studio inspector layout', () => {
  it('reserves the inspector column when the page itself is selected', () => {
    // The page-settings panel is what opens on load, before any interaction: selecting the
    // page root has to set the same layout state as selecting a block inside it.
    expect(studioLayoutClass(null, 'n_page', 'n_page')).toContain('selection-open');
    expect(studioLayoutClass(null, 'n_hd01', 'n_page')).toContain('selection-open');
  });

  it('does not reserve it when the panel is hidden or nothing is selected', () => {
    expect(studioLayoutClass('add', 'n_hd01', 'n_page')).toBe('tools-open');
    expect(studioLayoutClass(null, undefined, undefined)).toBe('');
    // Closing the panel clears the selection, so the rail track goes away with it.
    expect(studioLayoutClass(null, '', 'n_page')).toBe('');
  });

  it('closes the panel when its close button is used', () => {
    // The button is labelled "Close element settings" but only re-selected the page root,
    // so the panel could not be dismissed at any width: the user had no way past it.
    const source = readFileSync(join(process.cwd(), 'src/platform/site/studio/NativeStudio.tsx'), 'utf8');
    expect(source).toContain("onClick={()=>setSelected('')}>×</button>");
    expect(source).not.toContain('onClick={()=>history&&setSelected(history.tree.id)}>×</button>');
  });

  it('keeps the inspector to a rail width, never the canvas width', () => {
    const panel = rule('.mz-editor .studio-layers,.mz-editor .studio-inspector{');
    expect(panel).toContain('max-width:348px');
    expect(panel).toContain('justify-self:start');
  });

  it('gives the canvas its own column whenever the inspector can be visible', () => {
    // selection-open is the state the layout state now follows; without a third track the
    // panel and the canvas share a cell and the panel paints over the page.
    const grid = rule('.mz-editor.tools-open .studio-workspace,.mz-editor.selection-open .studio-workspace,');
    expect(grid).toContain('78px 348px minmax(0,1fr)');
    expect(rule('.mz-editor.tools-open .studio-canvas,.mz-editor.selection-open .studio-canvas{')).toContain('grid-column:3');
  });
});

describe('the inspector folds away in a half-width window', () => {
  it('folds only while something is open', () => {
    expect(studioLayoutClass(null, 'n_hd01', 'n_page', true)).toBe('selection-open panel-collapsed');
    expect(studioLayoutClass('add', 'n_hd01', 'n_page', true)).toBe('tools-open panel-collapsed');
    // Nothing to fold when neither a rail panel nor a selected node is open.
    expect(studioLayoutClass(null, undefined, undefined, true)).toBe('');
    expect(studioLayoutClass(null, 'n_hd01', 'n_page', false)).toBe('selection-open');
  });

  it('keeps the panel a column between the phone layout and the wide grid', () => {
    const band = css.slice(css.indexOf('@media (min-width:561px) and (max-width:900px){'));
    const rule = band.slice(0, 900);
    // A narrower column than the 348px rail, and the canvas keeps its own track.
    expect(rule).toContain('78px 300px minmax(0,1fr)');
    // Folded: the panel leaves the grid, the canvas takes the track it frees.
    expect(rule).toContain('.mz-editor.panel-collapsed .studio-workspace');
    expect(rule).toContain('78px minmax(0,1fr)');
    expect(rule).toContain('.mz-editor.panel-collapsed .studio-inspector,.mz-editor.panel-collapsed .studio-layers{display:none}');
    expect(rule).toContain('.mz-editor.panel-collapsed .studio-canvas{grid-column:2}');
  });

  it('drops the bottom sheet down to a phone width', () => {
    // The sheet used to start at 700px, so a split window lost the canvas entirely.
    expect(css).not.toContain('@media (max-width:700px){\n .mz-editor .studio-top');
    const phone = css.slice(css.indexOf('@media (max-width:560px){'));
    expect(phone).toContain('.mz-editor .studio-inspector');
    expect(phone).toContain('position:fixed!important');
  });

  it('hides the fold button until it can do something', () => {
    expect(css).toContain('.mz-editor .mz-inspector-toggle{display:none');
    expect(css).toContain('.mz-editor.panel-collapsed .mz-inspector-toggle{display:inline-flex}');
  });
});
