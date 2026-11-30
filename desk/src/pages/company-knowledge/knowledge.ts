// What helpdesk.api.company_knowledge sends (docs/messages.md, company knowledge)

export interface KnowledgeMeta {
  counts: Record<string, number>;
  can_edit: boolean;
  is_manager: boolean;
  kinds: string[];
  purposes: string[];
  link_types: string[];
  /** "meaning" when an embedding model is chosen, else "keywords" */
  search_mode: "meaning" | "keywords";
  /** "Company knowledge in AI replies" is on */
  in_replies: boolean;
  expiring_days: number;
}

export interface KnowledgeRow {
  name: string;
  kind: string;
  title: string;
  status: "Draft" | "Published";
  purposes: string;
  price_allowed: boolean;
  valid_from: string | null;
  valid_to: string | null;
  review_on: string | null;
  team: string;
  modified: string;
  /** how the item is found now: "meaning", "keywords", or "no" (a draft, an ended item) */
  search: "meaning" | "keywords" | "no";
  expired: boolean;
  expiring: boolean;
  review_due: boolean;
}

export interface KnowledgeLink {
  link_type: string;
  url: string;
  content_post: string;
  meta_post_id?: string;
}

export interface KnowledgeItem {
  name?: string;
  kind: string;
  title: string;
  status: "Draft" | "Published";
  purposes: string;
  price_allowed: boolean;
  valid_from: string | null;
  valid_to: string | null;
  text: string;
  send_file: string | null;
  team: string | null;
  review_on: string | null;
  links: KnowledgeLink[];
  indexed_on?: string | null;
  modified?: string;
  modified_by?: string;
  can_edit?: boolean;
  expired?: boolean;
  expiring?: boolean;
  review_due?: boolean;
}

export interface ContentPost {
  post: string;
  title: string;
  customer: string;
  link_type: string;
  url: string;
  meta_post_id: string;
  published_on: string | null;
}

export interface UsedItem {
  name: string;
  title: string;
  kind: string;
  source: "Company knowledge" | "Knowledge base";
}

export interface AskResult {
  reply: string;
  before_filter?: string;
  step: "answer" | "question" | "handover" | "summary" | "record" | "error";
  used: UsedItem[];
  found: UsedItem[];
  notes: string[];
}
