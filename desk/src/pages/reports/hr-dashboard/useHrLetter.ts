/**
 * A letter drawn from a job offer (docs/hr-dashboard.md, "Editing the letter's text"): which one,
 * HR's own text of it, and the letter as its PDF prints it, redrawn as they change. The job
 * offer's page and the appointment letter's both use it.
 */
import { watchDebounced } from "@vueuse/core";
import { createResource } from "frappe-ui";
import { computed, ref } from "vue";
import type { LetterSection } from "./hrOffer";
import type { Doc } from "./hrRecord";

type Texts = Record<string, LetterSection[]>;

/**
 * `url`: what draws it, preview_job_offer or its like. `opened`: the offer as the page has it,
 * none while it loads, and what the hub keeps of the letter.
 */
export function useHrLetter(
  url: string,
  opened: () => { offer: Doc | null; letter?: string | null; texts?: Texts }
) {
  /** the letters' text changed here and not saved yet, by letter */
  const edits = ref<Texts>({});
  const textChanged = computed(() => Object.keys(edits.value).length > 0);
  /** the letter picked by hand, else the one kept; the hub picks by role */
  const picked = ref("");
  const chosen = computed(() => picked.value || opened().letter || "");
  /** HR's own text, saved or not, by letter */
  const texts = computed<Texts>(() => ({ ...opened().texts, ...edits.value }));

  const letter = createResource({
    url,
    makeParams: () => ({
      doc: JSON.stringify(opened().offer),
      letter: chosen.value || undefined,
      texts: JSON.stringify(texts.value),
    }),
  });
  const current = computed<string>(
    () => chosen.value || letter.data?.letter || ""
  );
  /** the hub's text of the letter shown; none while another one is on its way */
  const standardText = computed<LetterSection[]>(() =>
    letter.data?.letter === current.value ? letter.data.sections : []
  );
  const ownText = computed<LetterSection[] | undefined>(
    () => texts.value[current.value]
  );
  /** the letter doesn't say what the job is yet; the standard one leaves that to HR */
  const needsDuties = computed(() => !!letter.data?.needs_duties);

  function setText(value: LetterSection[]) {
    edits.value = { ...edits.value, [current.value]: value };
  }
  function draw() {
    // a newer drawing drops the one still on its way, so a slow answer can't land last
    if (letter.loading) letter.abort();
    // a failure shows above the letter
    letter.fetch().catch(() => {});
  }
  watchDebounced(
    () => {
      const { offer } = opened();
      return !!offer && JSON.stringify([offer, chosen.value, texts.value]);
    },
    (values) => values && draw(),
    { debounce: 500 }
  );

  return {
    edits,
    textChanged,
    picked,
    letter,
    current,
    standardText,
    ownText,
    needsDuties,
    setText,
    draw,
  };
}
