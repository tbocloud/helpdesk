/**
 * One HR record on the hub: read from the ERP site laid out as its desk form, changed here,
 * and saved or acted on there as the signed-in person (TBO Smart's get_hr_doc, save_hr_doc,
 * act_on_hr_doc). The record page and the dialog that makes a setup record both use it.
 */
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { createResource } from "frappe-ui";
import { computed, ref } from "vue";
import { missingFields, type Doc, type RecordAnswer } from "./hrRecord";

type Opened = {
  doctype: string;
  /** none for a new record */
  name?: string | null;
  /** a new record made from another (an Employee from its onboarding) */
  fromDoctype?: string;
  fromName?: string;
};

export function useHrRecord(opened: () => Opened) {
  const answer = ref<RecordAnswer | null>(null);
  /** the record's values as the person changes them */
  const doc = ref<Doc>({});
  // the values as last read or saved, to tell what changed
  const kept = ref("");
  const error = ref("");

  function take(data: RecordAnswer) {
    answer.value = data;
    kept.value = JSON.stringify(data.doc);
    doc.value = JSON.parse(kept.value);
    error.value = "";
  }

  const load = createResource({
    url: "helpdesk.api.hr_actions.get_hr_doc",
    makeParams: () => {
      const o = opened();
      return {
        doctype: o.doctype,
        name: o.name || undefined,
        from_doctype: o.fromDoctype,
        from_name: o.fromName,
      };
    },
    onSuccess: take,
  });

  const saving = createResource({
    url: "helpdesk.api.hr_actions.save_hr_doc",
    onSuccess: take,
    onError(e: unknown) {
      error.value = errorText(e, __("The ERP site didn't take that."));
    },
  });

  const acting = createResource({
    url: "helpdesk.api.hr_actions.act_on_hr_doc",
    onSuccess(data: RecordAnswer) {
      if (!data.deleted) take(data);
    },
    onError(e: unknown) {
      error.value = errorText(e, __("The ERP site didn't take that."));
    },
  });

  const isNew = computed(() => !!doc.value.__islocal);
  /** the values differ from those read or saved last */
  const changed = computed(
    () => !!answer.value && JSON.stringify(doc.value) !== kept.value
  );
  const missing = computed(() =>
    answer.value ? missingFields(answer.value, doc.value) : []
  );

  /** Save, Submit or Update; resolves to the saved answer, or null when refused. */
  async function save(action: "Save" | "Submit" | "Update" = "Save") {
    if (missing.value.length) {
      error.value = __("Fill in {0} first.", missing.value.join(", "));
      return null;
    }
    error.value = "";
    const o = opened();
    try {
      return (await saving.submit({
        doc: JSON.stringify(doc.value),
        action,
        from_doctype: isNew.value ? o.fromDoctype : undefined,
        from_name: isNew.value ? o.fromName : undefined,
      })) as RecordAnswer;
    } catch {
      return null;
    }
  }

  /** cancel, delete, amend or a workflow action; resolves to the answer, or null when refused. */
  async function act(
    action: "cancel" | "delete" | "amend" | "workflow",
    workflowAction?: string
  ) {
    error.value = "";
    try {
      return (await acting.submit({
        doctype: answer.value!.doctype,
        name: doc.value.name,
        action,
        workflow_action: workflowAction,
      })) as RecordAnswer;
    } catch {
      return null;
    }
  }

  const running = createResource({
    url: "helpdesk.api.hr_actions.run_hr_doc_method",
    onSuccess: take,
    onError(e: unknown) {
      error.value = errorText(e, __("The ERP site didn't take that."));
    },
  });

  /** press one of the desk form's buttons; resolves to the answer, or null when refused */
  async function run(method: string) {
    error.value = "";
    try {
      return (await running.submit({
        doctype: answer.value!.doctype,
        name: doc.value.name,
        doc_method: method,
      })) as RecordAnswer;
    } catch {
      return null;
    }
  }

  return {
    answer,
    doc,
    error,
    load,
    saving,
    acting,
    running,
    run,
    isNew,
    changed,
    missing,
    save,
    act,
  };
}
