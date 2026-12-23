export { cn } from "cn"

/** After a mistake, what's in the field can be typed over. Only when someone is still in it: a field never gets the focus by itself. */
export const typeAgain = (field: HTMLInputElement | null) => {
  if (field && field === document.activeElement) field.select();
};
