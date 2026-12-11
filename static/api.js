/* =========================================================
   api.js - one small helper used by every page to talk to
   the back end (app.py).

   fetch() sends a request to the server and waits for the reply.
   Because waiting takes time, it's "asynchronous": we use the
   words async/await so the code reads top-to-bottom anyway.
   ========================================================= */

async function api(method, url, body) {
  const options = { method: method, headers: {} };
  if (body instanceof FormData) {
    options.body = body; // a file upload: the browser sets the headers itself
  } else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body); // turn the JS object into JSON text
  }

  let response;
  try {
    response = await fetch(url, options);
  } catch (networkError) {
    // This happens if app.py isn't running.
    throw new Error("Can't reach the Job Desk server. Is app.py running?");
  }

  // Turn the JSON reply back into a JS object (or {} if there's no body)
  const data = await response.json().catch(function () {
    return {};
  });

  // response.ok is true for success codes (200-299)
  if (!response.ok) {
    throw new Error(data.error || "Something went wrong (code " + response.status + ").");
  }
  return data;
}
