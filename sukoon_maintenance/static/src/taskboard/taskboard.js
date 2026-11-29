/** @odoo-module **/
// Sukoon maintenance Taskboard (back office client action).
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

// Same fonts as the Sukoon website (loaded once, shared with the compliance pages).
if (!document.getElementById("sk-fonts")) {
    const link = document.createElement("link");
    link.id = "sk-fonts";
    link.rel = "stylesheet";
    link.href = "https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600&family=Karla:wght@400;500;700&display=swap";
    document.head.appendChild(link);
}

const initials = (name) => (name || "?").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
const FILTERS = [
    { key: "all", label: "All", states: null },
    { key: "review", label: "To review", states: ["reported", "in_review", "owner_rejected", "escalated"] },
    { key: "waiting", label: "Waiting for owner", states: ["awaiting_owner"] },
    { key: "approved", label: "To assign", states: ["approved"] },
    { key: "progress", label: "In progress", states: ["assigned", "working", "waiting_parts"] },
    { key: "resolved", label: "Supervisor check", states: ["resolved", "under_review"] },
    { key: "closed", label: "Closed", states: ["closed"] },
];
const STATE_WEIGHT = {
    escalated: 0, reported: 1, in_review: 2, owner_rejected: 3, approved: 4, resolved: 5, under_review: 5,
    assigned: 6, working: 7, waiting_parts: 8, awaiting_owner: 9, closed: 10,
};

export class TaskBoard extends Component {
    static template = "sukoon_maintenance.TaskBoard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.filters = FILTERS;
        this.statFilters = FILTERS.filter((f) => f.key !== "all");
        this.state = useState({ data: null, filter: "all", search: "", sort: "attention", dialog: null, busy: false });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("sukoon.issue", "get_taskboard_data", []);
    }

    get initials() {
        return initials(this.state.data.user);
    }

    get rows() {
        const { data, filter, search, sort } = this.state;
        const f = FILTERS.find((x) => x.key === filter);
        const q = search.trim().toLowerCase();
        let rows = data.rows.filter((r) => !f.states || f.states.includes(r.state));
        if (q) {
            rows = rows.filter((r) =>
                [r.name, r.title, r.property, r.assignee].join(" ").toLowerCase().includes(q)
            );
        }
        const sorters = {
            attention: (a, b) =>
                STATE_WEIGHT[a.state] - STATE_WEIGHT[b.state] || a.priority_rank - b.priority_rank || b.id - a.id,
            priority: (a, b) => a.priority_rank - b.priority_rank || b.id - a.id,
            property: (a, b) => a.property.localeCompare(b.property),
        };
        return [...rows].sort(sorters[sort]);
    }

    setFilter(key) {
        this.state.filter = key;
    }

    stars(n) {
        return "★".repeat(n);
    }

    open(row) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "sukoon.issue",
            res_id: row.id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    // ---- dialogs (assign / resolve) ----
    openAssign(row) {
        this.state.dialog = { kind: "assign", row, userId: row.assignee_id || "", notes: "" };
    }

    openResolve(row) {
        this.state.dialog = { kind: "resolve", row, userId: "", notes: "" };
    }

    openEscalate(row) {
        this.state.dialog = { kind: "escalate", row, userId: "", notes: "" };
    }

    openNotReady(row) {
        this.state.dialog = { kind: "not_ready", row, userId: "", notes: "" };
    }

    async quick(row, action, message) {
        if (this.state.busy) return;
        this.state.busy = true;
        try {
            await this.orm.call("sukoon.issue", "taskboard_do", [[row.id], action, ""]);
            this.notification.add(`${row.name}: ${message}`, { type: "success" });
            await this.load();
        } finally {
            this.state.busy = false;
        }
    }
    closeDialog() {
        this.state.dialog = null;
    }

    get canConfirm() {
        const d = this.state.dialog;
        if (!d || this.state.busy) return false;
        return d.kind === "assign" ? !!d.userId : !!d.notes.trim();
    }

    async confirm() {
        const d = this.state.dialog;
        if (!this.canConfirm) return;
        this.state.busy = true;
        try {
            if (d.kind === "assign") {
                await this.orm.call("sukoon.issue", "taskboard_assign", [[d.row.id], parseInt(d.userId)]);
                this.notification.add(`${d.row.name} assigned.`, { type: "success" });
            } else {
                // dialog kinds (resolve / escalate / not_ready) match the taskboard_do action names
                await this.orm.call("sukoon.issue", "taskboard_do", [[d.row.id], d.kind, d.notes]);
                const messages = {
                    resolve: "marked completed. The supervisor will check the property.",
                    escalate: "escalated to the supervisor.",
                    not_ready: "sent back to the staff member.",
                };
                this.notification.add(`${d.row.name} ${messages[d.kind]}`, { type: "success" });
            }
            this.state.dialog = null;
            await this.load();
        } finally {
            this.state.busy = false;
        }
    }
}
registry.category("actions").add("sukoon_taskboard", TaskBoard);