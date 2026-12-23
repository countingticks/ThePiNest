const time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const count = new Intl.NumberFormat("en-US");

const GB = 1024 ** 3;

export const clock = (seconds: number) => time.format(seconds * 1000);
export const date = (seconds: number) => day.format(seconds * 1000);
export const number = (n: number) => count.format(n);
export const isToday = (seconds: number) => new Date(seconds * 1000).toDateString() === new Date().toDateString();

/** Bytes as GB with at most one decimal: 0.5, 6.2, 469. */
export const gb = (bytes: number) => String(Number((bytes / GB).toFixed(bytes < 100 * GB ? 1 : 0)));
export const wholeGb = (bytes: number) => Math.round(bytes / GB);

export function duration(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  if (days) return `${days} ${days === 1 ? "day" : "days"}${hours % 24 ? ` ${hours % 24} h` : ""}`;
  if (hours) return `${hours} h${minutes % 60 ? ` ${minutes % 60} min` : ""}`;
  return minutes ? `${minutes} min` : "less than a minute";
}

/** 298 seconds as 4:58. */
export const countdown = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
