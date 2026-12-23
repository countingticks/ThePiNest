import type { ReactNode } from "react"
import { Menu as MenuPrimitive } from "@base-ui/react/menu"

/** Not modal, so opening one doesn't lock scrolling and shift the page. */
function Menu(props: MenuPrimitive.Root.Props) {
  return <MenuPrimitive.Root modal={false} {...props} />
}

const MenuTrigger = MenuPrimitive.Trigger

function MenuContent({ children }: { children: ReactNode }) {
  return (
    <MenuPrimitive.Portal>
      <MenuPrimitive.Positioner sideOffset={4} align="end" className="z-20">
        <MenuPrimitive.Popup className="menu surface min-w-49 rounded-xl bg-popover p-1.5 text-foreground shadow-[0_0_0_1px_var(--border),0_12px_32px_rgb(10_10_9/0.28)] outline-none">
          {children}
        </MenuPrimitive.Popup>
      </MenuPrimitive.Positioner>
    </MenuPrimitive.Portal>
  )
}

function MenuItem(props: Omit<MenuPrimitive.Item.Props, "className">) {
  return (
    <MenuPrimitive.Item
      className="flex min-h-11 cursor-pointer items-center rounded-lg px-3 text-[15px] whitespace-nowrap outline-none select-none data-disabled:cursor-default data-disabled:opacity-45 data-highlighted:bg-muted"
      {...props}
    />
  )
}

export { Menu, MenuTrigger, MenuContent, MenuItem }
