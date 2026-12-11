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
    const links = panel.querySelector("[data-reference-links]");
    const hint = panel.querySelector("[data-reference-hint]");
    function update() {
        const urls = references(title.value, artist.value);
        links.hidden = !urls;
        hint.hidden = Boolean(urls);
        panel.querySelectorAll("[data-reference-type]").forEach(link => {
            if (urls) link.href = urls[link.dataset.referenceType];
            else link.removeAttribute("href");
        });
    }
    title.addEventListener("input", update);
    artist.addEventListener("input", update);
    update();
})();
