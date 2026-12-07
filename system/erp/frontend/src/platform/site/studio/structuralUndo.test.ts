// Structural changes go through the same undo stack as text edits: nothing may change the
// shape of the tree without a step that restores it.
import { expect, it } from 'vitest';
import { toPageTree } from './pagetree';
import { initialProject } from './model';
import { changeStructure } from './nativeStructure';
import { nativeUndo } from './nativeTree';

const fresh = () => {
  const tree = toPageTree(initialProject);
  return { tree, state: { tree, past: [] as typeof tree[], future: [] as typeof tree[] } };
};

it('restores the exact tree after a preset adds blocks', () => {
  const { tree, state: start } = fresh();
  const after = changeStructure(start, { kind: 'preset', preset: 'hero' });
  const back = nativeUndo(after);
  expect(back.tree).toEqual(tree);
});

it('unwinds several structural changes in order', () => {
  const { tree, state: start } = fresh();
  let state = changeStructure(start, { kind: 'preset', preset: 'hero' });
  state = changeStructure(state, { kind: 'preset', preset: 'check_list' });
  state = changeStructure(state, { kind: 'preset', preset: 'story' });
  expect(state.past).toHaveLength(3);
  state = nativeUndo(state);
  state = nativeUndo(state);
  state = nativeUndo(state);
  expect(state.tree).toEqual(tree);
});

it('keeps a step for a change that lands in an existing column', () => {
  const { tree, state: start } = fresh();
  const row = tree.children!.find(n => n.type === 'columns')!;
  const column = row.children![0];
  const after = changeStructure(start, { kind: 'insert', parentId: column.id, id: 'n_undo1', type: 'text' });
  expect(after.past).toHaveLength(1);
  expect(nativeUndo(after).tree).toEqual(tree);
});
