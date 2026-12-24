// Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
// Repris de feature/chatbot (b8861c0), chatbot/frontend/src/components/Dialog.tsx
// Repris tel quel.
import { useLocale } from '../i18n'
import { useEffect, useRef, type ReactNode } from 'react'
import { Icon } from './Icon'

export function Dialog({ title, children, onClose }: {
  title: string
  children: ReactNode
  onClose: () => void
}) {
  const { t } = useLocale()
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])

  return (
    <dialog ref={ref} aria-labelledby="dialog-title" onCancel={onClose}
      onClick={event => { if (event.target === ref.current) onClose() }}>
      <div className="dialog-body">
        <div className="dialog-heading">
          <h2 id="dialog-title">{title}</h2>
          <button className="icon-button" aria-label={t('Close')} onClick={onClose}><Icon name="close" /></button>
        </div>
        {children}
      </div>
    </dialog>
  )
}
