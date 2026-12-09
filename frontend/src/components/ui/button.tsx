import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

const buttonVariants = cva("inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl text-sm font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-orange-500", {
  variants: {
    variant: { default: "button-primary", outline: "border border-[var(--border)] bg-[var(--surface)] hover:bg-black/5 dark:hover:bg-white/5", secondary: "bg-slate-100 text-slate-900 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-100", ghost: "hover:bg-black/5 dark:hover:bg-white/5", destructive: "bg-red-600 text-white hover:bg-red-700" },
    size: { default: "h-10 px-4 py-2", sm: "h-9 rounded-lg px-3", lg: "h-12 px-6", icon: "size-10" },
  }, defaultVariants: { variant: "default", size: "default" },
});

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants>;
export function Button({ className, variant, size, ...props }: ButtonProps) { return <button className={cn(buttonVariants({ variant, size }), className)} {...props} />; }
