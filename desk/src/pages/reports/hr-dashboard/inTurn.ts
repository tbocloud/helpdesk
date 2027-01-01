/** Runs the jobs given to it a few at a time, in the order they came. */
const AT_ONCE = 2;
const waiting: (() => Promise<unknown>)[] = [];
let running = 0;

export function inTurn(job: () => Promise<unknown>) {
  waiting.push(job);
  next();
}

function next() {
  if (running >= AT_ONCE) return;
  const job = waiting.shift();
  if (!job) return;
  running++;
  job()
    .catch(() => {})
    .finally(() => {
      running--;
      next();
    });
}
