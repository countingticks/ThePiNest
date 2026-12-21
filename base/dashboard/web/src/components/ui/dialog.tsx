import type { ReactNode } from "react"
import { Dialog as DialogPrimitive } from "@base-ui/react/dialog"
import { cn } from "cn"

/** Near the top of the window on a desktop, a sheet from the bottom edge on a phone. */
function Dialog({ open, onClose, wide, children }: { open: boolean; onClose: () => void; wide?: boolean; children: ReactNode }) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Backdrop className="fixed inset-0 z-20 bg-[rgb(10_10_9/0.72)]" />
        <DialogPrimitive.Viewport className="fixed inset-0 z-20 flex items-start justify-center px-4 pt-[min(18vh,170px)] pb-4 phone:items-end phone:p-0">
          <DialogPrimitive.Popup
            className={cn(
              "surface-light max-h-full w-full overflow-auto rounded-2xl bg-card p-7 text-card-foreground outline-none phone:max-h-[92%] phone:rounded-b-none phone:px-5 phone:pt-6 phone:pb-5",
              wide ? "max-w-[880px]" : "max-w-[440px] phone:max-w-none"
            )}
          >
            {children}
          </DialogPrimitive.Popup>
        </DialogPrimitive.Viewport>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  )
}

function DialogTitle({ children }: { children: ReactNode }) {
  return (
    <DialogPrimitive.Title className="font-serif text-2xl leading-8 font-medium tracking-[-0.01em]">{children}</DialogPrimitive.Title>
  )
}

function DialogText({ children }: { children: ReactNode }) {
  return (
    <DialogPrimitive.Description className="mt-2 text-base text-pretty text-muted-foreground">{children}</DialogPrimitive.Description>
  )
}

function DialogButtons({ children }: { children: ReactNode }) {
  return <div className="mt-7 flex justify-end gap-2 phone:*:flex-1">{children}</div>
}

export { Dialog, DialogTitle, DialogText, DialogButtons }
