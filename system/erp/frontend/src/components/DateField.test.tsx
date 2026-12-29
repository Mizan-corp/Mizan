// @vitest-environment jsdom
// The shared date field: its words follow the page's language, and its calendar works without a mouse.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { useI18nStore } from '@/i18n'
import { DateField, monthsFrom, weeksOf } from '@/components/app/date-field'

const plain = (s: string | null | undefined) => (s ?? '').replace(/[\u2066-\u2069]/g, '')
const picked = vi.fn()

function Field({ start = '2026-12-20', ...rest }: { start?: string; min?: string; max?: string; clearable?: boolean }) {
  const [value, setValue] = useState(start)
  return <><label htmlFor="d">x</label><DateField id="d" value={value} onChange={(v) => { picked(v); setValue(v) }} {...rest} /></>
}
const open = async (props = {}) => {
  render(<Field {...props} />)
  fireEvent.click(screen.getByLabelText('x'))
  return screen.findByRole('grid')
}
const press = (key: string) => fireEvent.keyDown(document.activeElement!, { key })
const on = () => plain(document.activeElement?.getAttribute('aria-label'))

afterEach(() => {
  cleanup()
  picked.mockClear()
  document.documentElement.dir = 'rtl'
  useI18nStore.getState().setLocale('ar')
})

describe('the days', () => {
  it('keeps to the month when it is shorter', () => {
    expect(monthsFrom('2026-01-31', 1)).toBe('2026-02-28')
    expect(monthsFrom('2026-03-31', -1)).toBe('2026-02-28')
    expect(monthsFrom('2026-12-15', 1)).toBe('2027-01-15')
  })
  it('lays the month out in weeks from Saturday', () => {
    const weeks = weeksOf('2026-12-20')
    expect(weeks[0][0]).toBe('2026-11-28')
    expect(weeks.at(-1)).toContain('2026-12-31')
    expect(weeksOf('2026-08-15')[0][0]).toBe('2026-08-01') // it starts on a Saturday
  })
})

describe('the field', () => {
  it('writes its date in the page’s language', () => {
    render(<Field />)
    expect(plain(screen.getByLabelText('x').textContent)).toBe('20 ديسمبر 2026')
    cleanup()
    useI18nStore.getState().setLocale('en')
    render(<Field />)
    expect(plain(screen.getByLabelText('x').textContent)).toBe('20 Dec 2026')
  })

  it('opens on its date and picks another', async () => {
    const grid = await open()
    expect(on()).toBe('الأحد، 20 ديسمبر 2026')
    expect(plain(grid.querySelector('[aria-selected="true"]')?.textContent)).toBe('20')
    fireEvent.click(screen.getByText('25', { selector: 'button' }))
    expect(picked).toHaveBeenCalledWith('2026-12-25')
    expect(plain(screen.getByLabelText('x').textContent)).toBe('25 ديسمبر 2026')
  })

  it('moves by the arrows, the next day being to the left in Arabic', async () => {
    const grid = await open()
    grid.style.direction = 'rtl'
    press('ArrowLeft')
    expect(on()).toContain('21 ديسمبر')
    press('ArrowDown')
    expect(on()).toContain('28 ديسمبر')
    press('PageDown')
    expect(on()).toContain('28 يناير 2027')
    grid.style.direction = 'ltr'
    press('ArrowLeft')
    expect(on()).toContain('27 يناير 2027')
  })

  it('stops at its first and last days', async () => {
    await open({ min: '2026-12-18', max: '2026-12-22' })
    press('PageDown')
    expect(on()).toContain('22 ديسمبر')
    expect((screen.getByText('23', { selector: 'button' }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: 'الشهر اللي بعده' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('takes its date off when it may be empty', async () => {
    await open({ clearable: true })
    fireEvent.click(screen.getByRole('button', { name: 'امسح التاريخ' }))
    expect(picked).toHaveBeenCalledWith('')
    expect(screen.getByLabelText('x').textContent).toBe('اختار يوم')
  })
})
