import { Button as ButtonPrimitive } from "@base-ui/react/button"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

const buttonVariants = cva(
  "inline-flex h-9 shrink-0 items-center justify-center rounded-lg border text-sm whitespace-nowrap transition-opacity select-none hover:opacity-80 disabled:pointer-events-none disabled:opacity-40 phone:h-11 phone:min-w-11",
  {
    variants: {
      variant: {
        solid: "border-primary bg-primary px-3.5 font-medium text-primary-foreground",
        outline: "border-line px-3.5 font-medium text-foreground",
        danger: "border-destructive bg-destructive px-3.5 font-medium text-primary-foreground",
        text: "border-transparent px-3 text-muted-foreground",
        icon: "w-9 border-transparent text-muted-foreground",
      },
    },
    defaultVariants: { variant: "solid" },
  }
)

function Button({ className, variant, ...props }: ButtonPrimitive.Props & VariantProps<typeof buttonVariants>) {
  return <ButtonPrimitive data-slot="button" className={cn(buttonVariants({ variant }), className)} {...props} />
}

export { Button, buttonVariants }
