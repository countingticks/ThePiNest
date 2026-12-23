import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

/**
 * Round, without a line in any state, and with the same thin edge at the bottom, see `.raised` in index.css. The main one has the colour of the front door,
 * the others are a tint of their text's colour.
 */
const buttonVariants = cva(
  "inline-flex min-h-11 shrink-0 items-center justify-center gap-[7px] text-[15px] leading-5 whitespace-nowrap select-none disabled:pointer-events-none disabled:opacity-45",
  {
    variants: {
      variant: {
        solid: "bg-button text-primary-foreground [--edge:var(--button-edge)]",
        soft: "bg-soft text-foreground",
        danger: "bg-danger text-destructive-foreground [--edge:var(--danger-edge)]",
        remove: "bg-soft text-destructive",
        icon: "w-11 rounded-[10px] text-foreground transition-opacity hover:opacity-80",
      },
    },
    compoundVariants: [{ variant: ["solid", "soft", "danger", "remove"], className: "raised rounded-full px-5 font-medium" }],
    defaultVariants: { variant: "solid" },
  }
)

function Button({ className, variant, ...props }: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return <ButtonPrimitive data-slot="button" className={cn(buttonVariants({ variant }), className)} {...props} />
}

export { Button, buttonVariants }
