import { useCallback, useRef, type ReactNode, type RefObject } from "react"
import { Dialog as DialogPrimitive } from "@base-ui/react/dialog"
import { play, SMOOTH, still } from "@/motion"

/** Near the top of the window on a desktop, a sheet from the bottom edge on a phone. */
function Dialog({ open, onClose, start, children }: {
  open: boolean
  onClose: () => void
  /** What has the focus first, when it isn't the first thing in it. A field never has it by itself. */
  start?: RefObject<HTMLElement | null>
  children: ReactNode
}) {
  // While it closes, what was in it stays. Opened again, it begins from the start.
  const shown = useRef({ children, open, times: 0 })
  if (open) shown.current = { children, open, times: shown.current.times + (shown.current.open ? 0 : 1) }
  else shown.current.open = false
  /** When something in it comes or goes, such as an error, its edge glides to the new height. This runs before anyone sees it. */
  const inside = useCallback((el: HTMLDivElement | null) => {
    if (!el) return
    const popup = el.parentElement!
    let last = 0
    const watching = new ResizeObserver(() => {
      const from = popup.offsetHeight, was = last
      last = el.offsetHeight
      if (!was || was === last || still()) return
      popup.getAnimations().forEach((a) => a.id === "height" && a.cancel())
      const to = popup.offsetHeight
      // Without a movement on the way, it already has the new height.
      play(popup, "change", { height: [`${from === to ? to + was - last : from}px`, `${to}px`] }, { id: "height", duration: 240, easing: SMOOTH })
    })
    watching.observe(el)
    return () => watching.disconnect()
  }, [])
  const popup = useRef<HTMLDivElement>(null)
  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Backdrop className="backdrop fixed inset-0 z-20 bg-[rgb(10_10_9/0.66)]" />
        <DialogPrimitive.Viewport className="fixed inset-0 z-20 flex items-start justify-center px-4 pt-[min(18vh,150px)] pb-4 phone:items-end phone:p-0">
          <DialogPrimitive.Popup
            ref={popup}
            initialFocus={start ?? (() => (popup.current?.querySelector("input") ? popup.current : true))}
            className="dialog surface max-h-full w-full max-w-[460px] overflow-auto rounded-2xl bg-card p-7.5 text-foreground outline-none phone:max-h-[92%] phone:max-w-none phone:rounded-t-[20px] phone:rounded-b-none phone:px-5 phone:py-6.5"
          >
            <div ref={inside} key={shown.current.times}>{shown.current.children}</div>
          </DialogPrimitive.Popup>
        </DialogPrimitive.Viewport>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  )
}

function DialogTitle({ children }: { children: ReactNode }) {
  return (
    <DialogPrimitive.Title className="font-serif text-[27px] leading-[34px] font-medium tracking-[-0.01em]">{children}</DialogPrimitive.Title>
  )
}

function DialogText({ children }: { children: ReactNode }) {
  return (
    <DialogPrimitive.Description className="mt-2.5 text-base leading-[25px] text-pretty text-muted-foreground">{children}</DialogPrimitive.Description>
  )
}

function DialogButtons({ children }: { children: ReactNode }) {
  return <div className="mt-6.5 flex justify-end gap-2.5 phone:*:flex-1">{children}</div>
}

export { Dialog, DialogTitle, DialogText, DialogButtons }
