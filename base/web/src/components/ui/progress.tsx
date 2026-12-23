/** percent is undefined while nobody can say how far it is. */
function Progress({ label, percent }: { label: string; percent?: number | null }) {
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuenow={percent ?? undefined}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-2 overflow-hidden rounded-full bg-muted"
    >
      <div
        className={`h-full rounded-full bg-foreground transition-[width] duration-700 ${percent == null ? "animate-pulse" : ""}`}
        style={{ width: `${percent ?? 100}%` }}
      />
    </div>
  )
}

export { Progress }
