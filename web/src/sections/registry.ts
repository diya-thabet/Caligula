import {
  Activity as ActivityIcon, BookOpen, CalendarClock, Eye, FileText, Layers, ListChecks, Route, Scale, ScrollText, Signature,
  TextSearch, type LucideIcon,
} from "lucide-react";
import type { ComponentType } from "react";
import type { CaseOverview } from "../api/types";
import { Activity } from "./Activity";
import { Audit } from "./Audit";
import { CaseFile } from "./CaseFile";
import { Claims } from "./Claims";
import { Documents } from "./Documents";
import { Evidence } from "./Evidence";
import { Hypotheses } from "./Hypotheses";
import { Overview } from "./Overview";
import { Plan } from "./Plan";
import { Summary } from "./Summary";
import { Suspicions } from "./Suspicions";
import { Timeline } from "./Timeline";

export type SectionGroup = "Dossier" | "Evidence" | "Process";

export const SECTION_GROUPS: SectionGroup[] = ["Dossier", "Evidence", "Process"];

export interface Section {
  path: string;
  label: string;
  group: SectionGroup;
  Icon: LucideIcon;
  Component: ComponentType;
  count?: (c: CaseOverview) => number | undefined;
}

export const SECTIONS: Section[] = [
  { path: "", label: "Overview", group: "Dossier", Icon: BookOpen, Component: Overview },
  { path: "summary", label: "Summary", group: "Dossier", Icon: TextSearch, Component: Summary },
  { path: "casefile", label: "Case file", group: "Dossier", Icon: Signature, Component: CaseFile },

  { path: "claims", label: "Claims", group: "Evidence", Icon: ListChecks, Component: Claims },
  { path: "hypotheses", label: "Hypotheses", group: "Evidence", Icon: Layers, Component: Hypotheses },
  { path: "evidence", label: "Evidence", group: "Evidence", Icon: Scale, Component: Evidence, count: (c) => c.counts?.evidence },
  { path: "documents", label: "Documents", group: "Evidence", Icon: FileText, Component: Documents, count: (c) => c.counts?.documents },
  { path: "timeline", label: "Timeline", group: "Evidence", Icon: CalendarClock, Component: Timeline },

  { path: "plan", label: "Plan", group: "Process", Icon: Route, Component: Plan },
  { path: "activity", label: "Activity", group: "Process", Icon: ActivityIcon, Component: Activity, count: (c) => c.counts?.tool_calls },
  { path: "suspicions", label: "Suspicions", group: "Process", Icon: Eye, Component: Suspicions, count: (c) => c.counts?.open_suspicions },
  { path: "audit", label: "Audit log", group: "Process", Icon: ScrollText, Component: Audit },
];
