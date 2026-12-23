// The answer for a program of these pages that isn't here any more. Only a page from before an update asks for one, and it would stay white. Loading it
// again gets the new page. Not twice in a row, so that it can't go on forever when something else is wrong.
const last = Number(sessionStorage.getItem("pinest-gone"));
if (Date.now() - last > 10000) {
  sessionStorage.setItem("pinest-gone", String(Date.now()));
  location.reload();
}
