import type { ReactNode } from "react"
import { Menu as MenuPrimitive } from "@base-ui/react/menu"
import { cn } from "cn"

/** Not modal, so opening one doesn't lock scrolling and shift the page. */
function Menu(props: MenuPrimitive.Root.Props) {
  return <MenuPrimitive.Root modal={false} {...props} />
}

const MenuTrigger = MenuPrimitive.Trigger

function MenuContent({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <MenuPrimitive.Portal>
      <MenuPrimitive.Positioner sideOffset={4} align="end" className="z-10">
        <MenuPrimitive.Popup
          className={cn(
            "min-w-34 rounded-[10px] border bg-popover p-1 text-foreground shadow-[0_8px_24px_rgb(20_20_19/0.18)] outline-none",
            className
          )}
        >
          {children}
        </MenuPrimitive.Popup>
      </MenuPrimitive.Positioner>
    </MenuPrimitive.Portal>
  )
}

function MenuItem(props: Omit<MenuPrimitive.Item.Props, "className">) {
  return (
    <MenuPrimitive.Item
      className="flex h-9 cursor-pointer items-center rounded-md px-3 text-sm whitespace-nowrap outline-none select-none data-highlighted:bg-muted phone:h-11"
      {...props}
    />
  )
}

export { Menu, MenuTrigger, MenuContent, MenuItem }
