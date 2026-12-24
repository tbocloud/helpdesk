import { createResource } from "frappe-ui";
import { computed, shallowRef } from "vue";
import type { SalesReport } from "./salesReport";

/**
 * A sales report in two steps: the number cards and stages first (`brief`), then the whole
 * report, which takes many more reads of the ERP site. `load` starts over, for another month
 * or person; an answer to an earlier question is dropped.
 */
export function useSalesReport<T extends SalesReport>(
  url: string,
  params: () => Record<string, string | undefined>
) {
  const data = shallowRef<T>();
  let asked = 0;

  const first = createResource({ url });
  const whole = createResource({ url });

  async function load() {
    const turn = ++asked;
    const query = params();
    whole.error = null;
    try {
      const answer = (await first.submit({ ...query, brief: 1 })) as T;
      if (turn !== asked) return;
      data.value = answer;
      if (!answer.brief) return;
      const rest = (await whole.submit(query)) as T;
      if (turn === asked) data.value = rest;
    } catch {
      // each resource keeps its error, which the page shows; figures of another month or
      // person don't stay under it
      if (turn === asked && first.error) data.value = undefined;
    }
  }

  load();
  return {
    data,
    load,
    loading: computed(() => first.loading as boolean),
    /** the cards couldn't be read, or only the rest of the page */
    error: computed(() => first.error ?? whole.error),
    /** the rest of the page is still being read */
    pending: computed(() => !!data.value?.brief && !whole.error),
  };
}
