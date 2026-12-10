/* =========================================================
   Job Desk - master profile editor
   Lists (roles, education, projects, skills) are built from
   <template> blueprints in profile.html: one copy per item.
   Inputs carry data-field="..." so we know which value is which.
   ========================================================= */

const LISTS = ["roles", "education", "projects", "skills"];
const SIMPLE_FIELDS = ["name", "location", "phone", "email", "linkedin", "summary"];
// Fields stored as lists of lines (shown as one line per row in a textarea)
const LINE_FIELDS = ["bullets", "details"];

function addBlock(listName, values) {
  const template = document.getElementById("tpl-" + listName);
  const block = template.content.firstElementChild.cloneNode(true); // a fresh copy

  block.querySelectorAll("[data-field]").forEach(function (input) {
    const value = (values || {})[input.dataset.field];
    if (Array.isArray(value)) {
      input.value = value.join("\n");
    } else if (value) {
      input.value = value;
    }
  });
  block.querySelector("[data-remove]").addEventListener("click", function () {
    if (confirm("Remove this from your profile?")) block.remove();
  });
  document.getElementById(listName).appendChild(block);
}

// The "+ Add …" buttons
document.querySelectorAll("[data-add]").forEach(function (button) {
  button.addEventListener("click", function () {
    addBlock(button.dataset.add);
  });
});

async function loadProfile() {
  const profile = await api("GET", "/api/profile");
  SIMPLE_FIELDS.forEach(function (field) {
    document.getElementById("p-" + field).value = profile[field] || "";
  });
  document.getElementById("p-extras").value = (profile.extras || []).join("\n");

  LISTS.forEach(function (listName) {
    document.getElementById(listName).innerHTML = "";
    const items = profile[listName] || [];
    items.forEach(function (item) {
      addBlock(listName, item);
    });
    if (items.length === 0) addBlock(listName); // one empty block to start
  });
}

// Read everything on the page back into one profile object
function collectProfile() {
  const profile = {};
  SIMPLE_FIELDS.forEach(function (field) {
    profile[field] = document.getElementById("p-" + field).value;
  });
  profile.extras = document.getElementById("p-extras").value.split("\n");

  LISTS.forEach(function (listName) {
    profile[listName] = [];
    document.querySelectorAll("#" + listName + " .block").forEach(function (block) {
      const item = {};
      block.querySelectorAll("[data-field]").forEach(function (input) {
        const field = input.dataset.field;
        item[field] = LINE_FIELDS.includes(field) ? input.value.split("\n") : input.value;
      });
      profile[listName].push(item);
    });
  });
  return profile;
}

document.getElementById("profile-form").addEventListener("submit", async function (event) {
  event.preventDefault();
  try {
    await api("PUT", "/api/profile", collectProfile());
    await loadProfile(); // show the cleaned-up version (empty rows removed)
    const note = document.getElementById("saved-note");
    note.hidden = false;
    setTimeout(function () { note.hidden = true; }, 2500);
  } catch (error) {
    alert(error.message);
  }
});

loadProfile();
