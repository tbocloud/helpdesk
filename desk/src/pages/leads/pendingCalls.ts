// Calls without a result: tapping Call remembers the lead until a result is recorded or the
// call is dismissed with a reason (helpdesk.api.pending_calls, docs/leads.md).
import { __ } from "@/translation";
import { call, createResource } from "frappe-ui";
import type { CallOutcome } from "./callBatches";
import { computed, ref } from "vue";

export interface PendingCall {
  lead: string;
  lead_name: string;
  phone: string;
  /** the lead's number that was dialled (null: its main number) */
  number: string | null;
  /** the call in Today's calls it belongs to */
  item: string | null;
  /** the phone's own dialler, or MyOperator ringing the person's phone */
  via: "phone" | "myoperator";
  at: string;
}

interface PendingAnswer {
  count: number;
  calls: PendingCall[];
}

/** Why a call can be taken off without a result. */
export const DISMISS_REASONS = [
  { value: "Didn't call", label: __("I didn't call") },
  { value: "Tapped by mistake", label: __("Tapped by mistake") },
];

const list = createResource({
  url: "helpdesk.api.pending_calls.get_pending_calls",
});

/** The person's calls without a result, oldest first. */
export const pendingCalls = computed<PendingCall[]>(
  () => (list.data as PendingAnswer | undefined)?.calls ?? []
);

/** The lead whose result sheet should open now (set when the person comes back from a call). */
export const askFor = ref("");
/** Bumped when a call of Today's calls is answered from the call result sheet: the queue
 * reads again at once, so the call can't be answered twice from its row. */
export const queueChanged = ref(0);
// a call placed from the phone's dialler: the page loses focus, and the sheet opens on return
let awaitingReturn = "";

export function loadPendingCalls() {
  return list.reload();
}

export function setPendingCalls(answer: PendingAnswer) {
  list.setData(answer);
}

/** Remembers a call the person just placed, and arranges for the result sheet to follow. */
export function startCall(placed: {
  lead: string;
  lead_name?: string;
  phone?: string;
  number?: string | null;
  item?: string | null;
  via: "phone" | "myoperator";
}) {
  call("helpdesk.api.pending_calls.start_call", {
    ...placed,
    lead_name: placed.lead_name || null,
    phone: placed.phone || null,
    number: placed.number || null,
    item: placed.item || null,
  })
    .then((answer: PendingAnswer) => setPendingCalls(answer))
    // a reminder only: a failure must never stop the call
    .catch(() => {});
  // MyOperator rings the person's phone: the call box says when it is over
  if (placed.via === "phone") awaitingReturn = placed.lead;
}

/** The person is back on the page: ask about the call they left to make. */
export function cameBack() {
  loadPendingCalls();
  if (!awaitingReturn) return;
  askFor.value = awaitingReturn;
  awaitingReturn = "";
}

export function dismissCall(lead: string, reason: string) {
  return call("helpdesk.api.pending_calls.dismiss_pending_call", {
    lead,
    reason,
  }).then((answer: PendingAnswer) => setPendingCalls(answer));
}

/** The ERP site records the answer on the call in Today's calls, or logs it on the lead;
 * either way the call stops waiting. */
export function answerCall(
  pending: PendingCall,
  value: { outcome: CallOutcome; note: string; callback_at: string | null }
) {
  const request = pending.item
    ? call("helpdesk.api.call_batches.record_call_outcome", {
        batch_item: pending.item,
        lead: pending.lead,
        outcome: value.outcome,
        note: value.note || null,
        callback_at: value.callback_at,
        number: pending.number,
      })
    : call("helpdesk.api.leads.log_call", {
        lead: pending.lead,
        outcome: value.outcome,
        note: value.note,
        callback_at: value.callback_at,
        number: pending.number,
      });
  return request.then(() => {
    if (pending.item) queueChanged.value++;
  });
}

/** The call back times the sheet offers, as the ERP site takes them. */
export function callBackIn(hours: number) {
  return erpTime(new Date(Date.now() + hours * 3_600_000));
}

export function callBackTomorrow() {
  const day = new Date();
  day.setDate(day.getDate() + 1);
  day.setHours(10, 0, 0, 0);
  return erpTime(day);
}

/** A call back time for the hub: the moment itself (UTC), to the minute. The hub turns it
 * into the ERP site's own clock time, in the division's time zone: the browser's may be
 * another (a salesperson in Riyadh, the hub in India). */
export function erpTime(date: Date) {
  const minute = new Date(date);
  minute.setSeconds(0, 0);
  return minute.toISOString();
}
