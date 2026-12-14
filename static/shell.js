/* =========================================================
   Job Desk - the frame around every page
   Fills in the left icon rail and the top bar, so the menu
   lives in ONE place instead of being copied into every page.
   Each page just has:
     <aside class="rail" id="rail"></aside>
     <header class="appbar" id="appbar"></header>
   ========================================================= */

(function () {
  // Simple line icons (24x24, drawn with the text colour)
  const ICONS = {
    dashboard: '<rect x="3.5" y="3.5" width="7" height="7" rx="2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2"/><rect x="3.5" y="13.5" width="7" height="7" rx="2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    resume: '<path d="M7 3.5h7l4 4v13H7z"/><path d="M14 3.5v4h4M9.5 12h6M9.5 15.5h6"/>',
    apply: '<path d="M20.5 3.5L3.5 10.5l7 2.5 2.5 7z"/><path d="M10.5 13l5-5"/>',
    profile: '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20.5c1.2-3.8 4-5.5 7.5-5.5s6.3 1.7 7.5 5.5"/>',
  };

  const PAGES = [
    { href: "/", label: "Dashboard", icon: "dashboard" },
    { href: "/search", label: "Job Search", icon: "search" },
    { href: "/resume", label: "Resume", icon: "resume" },
    { href: "/apply", label: "Apply", icon: "apply" },
  ];

  function icon(name) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICONS[name] + "</svg>";
  }

  // Which page are we on? (/batch counts as Dashboard, /cover-letter as Resume)
  const path = location.pathname;
  function isActive(href) {
    if (href === "/") return path === "/" || path.startsWith("/batch");
    if (href === "/resume") return path.startsWith("/resume") || path.startsWith("/cover-letter");
    return path.startsWith(href);
  }

  // ----- Left rail: icons only (the name shows on hover) -----
  const rail = document.getElementById("rail");
  if (rail) {
    const links = PAGES.concat([{ href: "/profile", label: "Master profile", icon: "profile" }]);
    rail.innerHTML = '<a class="rail-logo" href="/" title="Job Desk">JD</a>' +
      links.map(function (page) {
        return '<a class="rail-link' + (isActive(page.href) ? " active" : "") + '" href="' +
          page.href + '" data-label="' + page.label + '" aria-label="' + page.label + '">' +
          icon(page.icon) + "</a>";
      }).join("");
  }

  // ----- Top bar: brand and your name -----
  const bar = document.getElementById("appbar");
  if (bar) {
    bar.innerHTML =
      '<a class="brand" href="/">job<span>desk</span></a>' +
      '<a class="me" href="/profile" title="Master profile">' +
      '<span class="me-avatar" id="me-avatar">·</span>' +
      '<span class="me-text"><strong id="me-name">Your profile</strong><small>Job seeker</small></span></a>';

    // Your name and initials from the master profile
    fetch("/api/profile").then(function (r) { return r.json(); }).then(function (profile) {
      if (!profile.name) return;
      const words = profile.name.split(/\s+/).filter(function (w) {
        return w && !/^(bin|binti|bt|b\.|a\/l|a\/p)$/i.test(w);
      });
      document.getElementById("me-name").textContent = words.slice(0, 2).join(" ");
      document.getElementById("me-avatar").textContent =
        (words[0] || "").charAt(0) + (words[1] || "").charAt(0);
    }).catch(function () { /* not important */ });
  }
})();
