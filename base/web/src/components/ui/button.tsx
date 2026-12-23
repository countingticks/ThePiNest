import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

/** Drawn like the house: round ends and its ink line. The main one has the colour of the front door. */
const buttonVariants = cva(
  "inline-flex min-h-11 shrink-0 items-center justify-center gap-[7px] text-[15px] leading-5 whitespace-nowrap select-none disabled:pointer-events-none disabled:opacity-45",
  {
    variants: {
      variant: {
        solid: "border-foreground bg-primary text-primary-foreground",
        outline: "border-foreground text-foreground",
        danger: "border-destructive bg-destructive text-destructive-foreground",
        remove: "border-transparent text-destructive",
        icon: "w-11 rounded-[10px] text-foreground transition-opacity hover:opacity-80",
      },
    },
    compoundVariants: [
      {
        variant: ["solid", "outline", "danger", "remove"],
        className:
          "rounded-full border-[1.75px] px-5 font-semibold transition-[box-shadow,transform] duration-150 hover:shadow-[inset_0_0_0_40px_rgb(128_120_110/0.16)] active:translate-y-px",
      },
    ],
    defaultVariants: { variant: "solid" },
  }
)

function Button({ className, variant, ...props }: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return <ButtonPrimitive data-slot="button" className={cn(buttonVariants({ variant }), className)} {...props} />
}

export { Button, buttonVariants }
