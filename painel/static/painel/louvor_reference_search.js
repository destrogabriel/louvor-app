/* Search only when the user follows a link; no automatic third-party calls. */
(function () {
    "use strict";
    function references(title, artist) {
        const query = [title, artist].map(value => String(value || "").trim()).filter(Boolean).join(" ");
        if (!String(title || "").trim()) return null;
        const google = new URL("https://www.google.com/search");
        google.searchParams.set("q", `site:cifraclub.com.br ${query} cifra`);
        const video = new URL("https://www.youtube.com/results");
        video.searchParams.set("search_query", query);
        const lesson = new URL("https://www.youtube.com/results");
        lesson.searchParams.set("search_query", `${query} videoaula`);
        return {chord: google.href, video: video.href, lesson: lesson.href};
    }
    if (typeof module !== "undefined" && module.exports) module.exports = {references};
    if (typeof document === "undefined") return;
    const panel = document.querySelector("[data-reference-search]");
    if (!panel) return;
    const title = document.getElementById("id_title");
    const artist = document.getElementById("id_artist");
    if (!title || !artist) return;
    const links = panel.querySelectorAll("[data-reference-type]");
    const hints = panel.querySelectorAll("[data-reference-hint]");
    function update() {
        const urls = references(title.value, artist.value);
        hints.forEach(hint => { hint.hidden = Boolean(urls); });
        links.forEach(link => {
            const url = urls && urls[link.dataset.referenceType];
            link.hidden = !url;
            if (url) link.href = url;
            else link.removeAttribute("href");
        });
    }
    title.addEventListener("input", update);
    artist.addEventListener("input", update);
    window.addEventListener("pageshow", update);
    update();
})();
