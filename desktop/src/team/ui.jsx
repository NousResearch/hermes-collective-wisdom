// The few small pieces the page draws that the plugin SDK does not export.
import { Codicon, DropdownMenuItem } from '@hermes/plugin-sdk'

const initials = name =>
  name.split(/[\s/_-]+/).filter(Boolean).slice(0, 2).map(word => word.charAt(0).toUpperCase()).join('')

/** A monogram chip: a person's or a skill's initials on a quiet tile. */
export function Avatar({ className = '', name }) {
  return <span aria-hidden className={`team-avatar ${className}`}>{initials(name)}</span>
}

/** A boxed note: `danger` for something that blocks, `warn` for something to know. */
export function Alert({ children, icon = 'warning', title, tone = 'warn' }) {
  return (
    <div className="team-alert" data-tone={tone} role={tone === 'danger' ? 'alert' : 'status'}>
      <Codicon name={icon} />
      <div>
        {title && <p className="team-alert-title">{title}</p>}
        {children && <div className="team-alert-body">{children}</div>}
      </div>
    </div>
  )
}

/** The square a checkbox-like row shows; the row itself carries the checked state. */
export function CheckMark({ checked }) {
  return (
    <span aria-hidden className="team-check" data-checked={checked || undefined}>
      {checked && <Codicon name="check" />}
    </span>
  )
}

/** A menu row of a one-of-many choice, marked when it is the current one. */
export function ChoiceItem({ children, chosen, onSelect }) {
  return (
    <DropdownMenuItem aria-checked={chosen} onSelect={onSelect} role="menuitemradio">
      <span aria-hidden className="team-choice-mark">{chosen && <Codicon name="check" />}</span>
      {children}
    </DropdownMenuItem>
  )
}
