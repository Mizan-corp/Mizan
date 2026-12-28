// @vitest-environment jsdom
// The app launcher is the shell's app switcher: every installed module needs a tile there or the
// only way in is typing the route. The Help Desk had none, so the owner could not reach the
// screen that holds the enquiries arriving from the website.
import {it,expect,vi,afterEach} from 'vitest';
import {createElement as h} from 'react';
import {render,screen,fireEvent,cleanup} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {ALL_SYSTEM_APPS, MizanAppLauncher} from './MizanAppLauncher';

vi.mock('@app/stores/modules', () => ({
  useModulesStore: () => ({activeModules: ['helpdesk'], hasModule: (id: string) => id === 'helpdesk'}),
}));
vi.mock('@app/lib/tenant', () => ({useTenantNav: () => ({tenantTo: (path: string) => path})}));
vi.mock('@/lib/sound', () => ({sound: {click: () => {}}}));

afterEach(cleanup);

it('lists the Help Desk as an app, in both languages, at its own route', () => {
  const tile = ALL_SYSTEM_APPS.find((app) => app.id === 'helpdesk');
  expect(tile).toBeDefined();
  expect(tile!.to).toBe('/helpdesk');
  expect(tile!.label).toBe('مكتب الخدمات والدعم');
  expect(tile!.labelEn).toBe('Help Desk');
});

it('every app tile names the route it opens, and the Help Desk is one of them', () => {
  for (const app of ALL_SYSTEM_APPS) expect(app.to.startsWith('/')).toBe(true);
  expect(ALL_SYSTEM_APPS.filter((app) => app.to === '/helpdesk')).toHaveLength(1);
});

it('shows the Help Desk tile and links to /helpdesk when the module is installed', () => {
  render(h(MemoryRouter, null, h(MizanAppLauncher)));
  fireEvent.click(screen.getByTitle('تطبيقات ميزان'));
  const link = screen.getByText('مكتب الخدمات والدعم').closest('a');
  expect(link).not.toBeNull();
  expect(link!.getAttribute('href')).toBe('/helpdesk');
  // In Arabic: no English name under it, and no English in the panel.
  expect(document.body.textContent).not.toMatch(/[A-Za-z]/);
});
