/** @odoo-module **/
// Marks the page with the class "o_sukoon_app" while the Sukoon app is open in the back office, so the brand
// styles (sukoon_core/static/src/brand/backend.scss) only apply inside Sukoon and never to Discuss, Settings etc.
import { registry } from "@web/core/registry";

const SUKOON_ROOT = "sukoon_core.menu_sukoon_root";

const sukoonAppClassService = {
    dependencies: ["menu"],
    start(env, { menu }) {
        const update = () => {
            const app = menu.getCurrentApp();
            document.body.classList.toggle("o_sukoon_app", !!app && app.xmlid === SUKOON_ROOT);
        };
        env.bus.addEventListener("MENUS:APP-CHANGED", update);
        update();
    },
};

registry.category("services").add("sukoon_app_class", sukoonAppClassService);
