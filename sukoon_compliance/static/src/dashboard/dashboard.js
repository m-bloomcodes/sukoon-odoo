/** @odoo-module **/
// Sukoon compliance pages: "DTCM Permits" and "Reminder log" (back office client actions).
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

// Same fonts as the Sukoon website (loaded once).
if (!document.getElementById("sk-fonts")) {
    const link = document.createElement("link");
    link.id = "sk-fonts";
    link.rel = "stylesheet";
    link.href = "https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600&family=Karla:wght@400;500;700&display=swap";
    document.head.appendChild(link);
}

const initials = (name) => (name || "?").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");

const dueText = (days) => {
    if (days === null || days === undefined) return "";
    if (days < 0) return `Expired ${-days} day${days === -1 ? "" : "s"} ago`;
    if (days === 0) return "Expires today";
    return `in ${days} day${days === 1 ? "" : "s"}`;
};

/* ------------------------------------------------------------------ */
/* DTCM Permits                                                         */
/* ------------------------------------------------------------------ */
const PERMIT_FILTERS = [
    { key: "all", label: "All", states: null },
    { key: "new", label: "New", states: ["new"] },
    { key: "pending", label: "Pending DTCM", states: ["submitted", "renewal"] },
    { key: "valid", label: "Valid", states: ["approved"] },
    { key: "expiring", label: "Expiring soon", states: ["expiring"] },
    { key: "expired", label: "Expired", states: ["expired"] },
    { key: "problem", label: "Rejected · Revoked", states: ["rejected", "revoked"] },
];
const WIZARDS = {
    submit: "sukoon_compliance.action_submit_wizard",
    decision: "sukoon_compliance.action_decision_wizard",
    revoke: "sukoon_compliance.action_revoke_wizard",
};

export class PermitsDashboard extends Component {
    static template = "sukoon_compliance.PermitsDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.filters = PERMIT_FILTERS;
        this.statFilters = PERMIT_FILTERS.filter((f) => f.key !== "all");
        this.dueText = dueText;
        this.state = useState({ data: null, filter: "all", search: "", sort: "attention" });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("sukoon.permit", "get_dashboard_data", []);
    }

    get initials() {
        return initials(this.state.data.user);
    }

    get rows() {
        const { data, filter, search, sort } = this.state;
        const f = PERMIT_FILTERS.find((x) => x.key === filter);
        const q = search.trim().toLowerCase();
        let rows = data.rows.filter((r) => !f.states || f.states.includes(r.state));
        if (q) {
            rows = rows.filter((r) =>
                [r.property, r.area, r.owner, r.permit_no, r.application_ref].join(" ").toLowerCase().includes(q)
            );
        }
        const byExpiry = (a, b) => (a.expiry || "9999").localeCompare(b.expiry || "9999");
        const sorters = {
            attention: (a, b) => a.priority - b.priority || byExpiry(a, b),
            expiry: byExpiry,
            name: (a, b) => a.property.localeCompare(b.property),
        };
        return [...rows].sort(sorters[sort]);
    }

    setFilter(key) {
        this.state.filter = key;
    }

    open(row) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "sukoon.permit",
            res_id: row.id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    async runStep(row, kind) {
        await this.action.doAction(WIZARDS[kind], {
            additionalContext: { default_permit_id: row.id },
            onClose: () => this.load(),
        });
    }

    downloadDocs(row) {
        this.action.doAction({ type: "ir.actions.act_url", url: `/sukoon/permit/${row.id}/documents.zip`, target: "self" });
    }

    dueClass(row) {
        if (row.days_left === null) return "";
        if (row.days_left < 0) return "sk-due--bad";
        if (row.state === "expiring" || row.days_left <= 30) return "sk-due--warn";
        return "sk-due--ok";
    }
}
registry.category("actions").add("sukoon_permits_dashboard", PermitsDashboard);

/* ------------------------------------------------------------------ */
/* Reminder log                                                         */
/* ------------------------------------------------------------------ */
const LOG_FILTERS = [
    { key: "all", label: "All" },
    { key: "sent", label: "Sent" },
    { key: "failed", label: "Failed" },
];

export class ReminderLog extends Component {
    static template = "sukoon_compliance.ReminderLog";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.filters = LOG_FILTERS;
        this.state = useState({ data: null, filter: "all", search: "", busy: false });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("sukoon.permit.reminder", "get_log_data", []);
    }

    get initials() {
        return initials(this.state.data.user);
    }

    get rows() {
        const { data, filter, search } = this.state;
        const q = search.trim().toLowerCase();
        return data.rows.filter(
            (r) =>
                (filter === "all" || r.status === filter) &&
                (!q || [r.property, r.owner, r.permit_no, r.recipients].join(" ").toLowerCase().includes(q))
        );
    }

    async resend(row) {
        this.state.busy = true;
        try {
            await this.orm.call("sukoon.permit.reminder", "action_resend", [[row.id]]);
            await this.load();
            const again = this.state.data.rows.find((r) => r.id === row.id);
            this.notification.add(
                again && again.status === "sent" ? "Reminder sent again." : `Still failing: ${again ? again.error : ""}`,
                { type: again && again.status === "sent" ? "success" : "danger" }
            );
        } finally {
            this.state.busy = false;
        }
    }

    openPermit(row) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "sukoon.permit",
            res_id: row.permit_id,
            views: [[false, "form"]],
            target: "current",
        });
    }
}
registry.category("actions").add("sukoon_reminder_log", ReminderLog);
