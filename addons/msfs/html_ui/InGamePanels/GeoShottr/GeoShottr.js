class GeoShottrPanel extends TemplateElement {
    connectedCallback() {
        super.connectedCallback();
        const url = "http://127.0.0.1:38735";
        const panel = this.querySelector("ingame-ui");
        const frame = this.querySelector("#controls");
        let heartbeat = 0;
        let active = false;
        const connect = () => {
            active = true;
            panel.style.visibility = "";
            frame.style.visibility = "hidden";
            frame.src = url + "/";
            heartbeat = Date.now();
        };
        panel.addEventListener("panelActive", connect);
        panel.addEventListener("panelInactive", () => { active = false; frame.src = "about:blank"; });
        window.addEventListener("message", event => {
            if (!active || event.origin !== url || event.source !== frame.contentWindow) return;
            if (event.data === "geo:online") {
                heartbeat = Date.now();
                frame.style.visibility = "visible";
            }
            if (event.data === "geo:hide") {
                panel.style.visibility = "hidden";
                const close = panel.querySelector(".closeButton, #CloseButton, .close-button");
                if (close) close.click();
                else setTimeout(() => { panel.style.visibility = ""; }, 5200);
            }
        });
        setInterval(() => { if (active && Date.now() - heartbeat > 5000) connect(); }, 2000);
        connect();
    }
}
window.customElements.define("ingamepanel-geoshottr", GeoShottrPanel);
