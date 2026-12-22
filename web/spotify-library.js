/* Spotify authorization for read-only access to saved tracks. */
(() => {
  "use strict";
  const clientKey = "recipeCoach.spotify.clientId";
  const sessionKey = "recipeCoach.spotify.session";
  const tokenUrl = "https://accounts.spotify.com/api/token";
  const origin = location.origin;
  const redirectUri = origin + "/spotify/callback";
  const validClient = /^[a-f0-9]{32}$/i;
  const validTrack = /^[A-Za-z0-9]{22}$/;
  const ui = {
    connect: $("#spotify-connect"),
    disconnect: $("#spotify-disconnect"),
    cancel: $("#spotify-cancel"),
    client: $("#spotify-client"),
    config: $("#spotify-settings"),
    redirect: $("#spotify-redirect"),
    status: $("#spotify-library-status"),
    list: $("#spotify-liked-tracks"),
    next: $("#spotify-liked-next"),
    retry: $("#spotify-liked-retry"),
  };

  let clientId = localStorage.getItem(clientKey) || "";
  let session = getStoredSession();
  let auth = null;
  let tracks = [];
  let offset = 0;
  let hasMore = false;
  let busy = false;
  let generation = 0;
  let status = "";

  function getStoredSession() {
    try {
      const value = JSON.parse(sessionStorage.getItem(sessionKey));
      return value?.clientId === clientId && value.refreshToken ? value : null;
    } catch (error) {
      return null;
    }
  }

  function remember(body, refreshToken) {
    if (!body.access_token || !Number.isFinite(body.expires_in)) throw new Error("Invalid Spotify response.");
    const token = body.refresh_token || refreshToken;
    if (!token) throw new Error("Spotify did not return a session. Please reconnect.");
    session = {
      clientId,
      accessToken: body.access_token,
      refreshToken: token,
      expiresAt: Date.now() + body.expires_in * 1000,
    };
    sessionStorage.setItem(sessionKey, JSON.stringify(session));
  }

  function setupStatus() {
    if (location.hostname === "localhost") return "Open the app at 127.0.0.1 before connecting Spotify.";
    if (!validClient.test(clientId)) return "Enter your Spotify app Client ID in connection settings.";
    return "Connect to load the songs saved in your Spotify library.";
  }

  function render() {
    ui.connect.hidden = !!session;
    ui.disconnect.hidden = !session;
    ui.cancel.hidden = !auth;
    ui.connect.disabled = !!auth || busy || location.hostname === "localhost" || !validClient.test(clientId);
    ui.next.hidden = !session || !hasMore;
    ui.next.disabled = busy;
    ui.retry.hidden = !session || busy || !status;
    ui.status.textContent = status || (session
      ? (busy ? "Loading Liked Songs…" : tracks.length ? tracks.length + " liked songs loaded." : "No playable saved songs found.")
      : setupStatus());
    ui.list.replaceChildren(...tracks.map(track => {
      const row = document.createElement("li");
      row.className = "music-track";
      const name = document.createElement("b");
      name.dir = "auto";
      name.textContent = track.name;
      const load = document.createElement("button");
      const queue = document.createElement("button");
      for (const [button, label, action] of [[load, "Load", selectMusic], [queue, "Queue", queueMusic]]) {
        button.type = "button";
        button.className = "btn o";
        button.textContent = label;
        button.setAttribute("aria-label", label + " " + track.name);
        button.onclick = () => action(track);
      }
      const link = document.createElement("a");
      link.href = spotifyLink(track);
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = "Spotify ↗";
      row.append(name, load, queue, link);
      return row;
    }));
  }

  function disconnect() {
    generation++;
    if (auth) finishAuth();
    session = null;
    sessionStorage.removeItem(sessionKey);
    tracks = [];
    offset = 0;
    hasMore = false;
    busy = false;
    status = "";
    if (music.source?.saved) clearMusic(false);
    music.queue = music.queue.filter(track => !track.saved);
    renderMusicQueue();
    refreshCookingControls();
    render();
  }

  const base64Url = bytes => btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const random = length => base64Url(crypto.getRandomValues(new Uint8Array(length)));

  function finishAuth() {
    const pending = auth;
    if (pending) {
      clearTimeout(pending.timeout);
      pending.channel?.close();
      pending.popup.close();
      auth = null;
    }
    return pending;
  }

  async function connect() {
    if (auth || busy || !validClient.test(clientId) || location.hostname === "localhost") return;
    const popup = window.open("about:blank", "recipeCoachSpotify", "popup,width=540,height=740");
    if (!popup) {
      status = "Use the mouse or keyboard to connect, and allow the Spotify pop-up.";
      render();
      return;
    }
    const pending = { popup, state: random(24), verifier: random(48), started: Date.now() };
    auth = pending;
    status = "Finish signing in and approve access in the Spotify window.";
    render();
    pending.timeout = setTimeout(() => {
      finishAuth();
      status = "Spotify sign-in expired. Try again.";
      render();
    }, 300000);
    if ("BroadcastChannel" in window) {
      pending.channel = new BroadcastChannel("recipe-coach-spotify:" + pending.state);
      pending.channel.onmessage = event => receiveAuth(event.data);
    }
    try {
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(pending.verifier));
      if (pending !== auth) return;
      const query = new URLSearchParams({
        client_id: clientId,
        response_type: "code",
        redirect_uri: redirectUri,
        scope: "user-library-read",
        state: pending.state,
        code_challenge_method: "S256",
        code_challenge: base64Url(new Uint8Array(digest)),
      });
      popup.location.replace("https://accounts.spotify.com/authorize?" + query);
    } catch (error) {
      if (pending !== auth) return;
      finishAuth();
      status = "Could not start Spotify sign-in. Open the app at 127.0.0.1 and try again.";
      render();
    }
  }

  async function requestToken(fields) {
    const response = await fetch(tokenUrl, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ client_id: clientId, ...fields }),
      signal: AbortSignal.timeout(12000),
    });
    if (!response.ok) throw new Error("Spotify could not authorize this session. Check the Client ID and registered redirect URI, then reconnect.");
    return response.json();
  }

  window.addEventListener("message", event => {
    if (event.origin === origin && auth && event.source === auth.popup) receiveAuth(event.data);
  });

  async function receiveAuth(data) {
    if (!auth || data?.type !== "recipe-coach-spotify" || data.state !== auth.state) return;
    const pending = finishAuth();
    if (!data.code || data.error) {
      status = "Spotify access was declined. Connect again to load your Liked Songs.";
      render();
      return;
    }
    const request = generation;
    busy = true;
    status = "Connecting to Spotify…";
    render();
    try {
      const body = await requestToken({
        grant_type: "authorization_code",
        code: data.code,
        redirect_uri: redirectUri,
        code_verifier: pending.verifier,
      });
      if (generation !== request) return;
      remember(body);
      busy = false;
      status = "";
      await loadLiked();
    } catch (error) {
      if (generation !== request) return;
      busy = false;
      status = error.message || "Could not connect to Spotify.";
      render();
    }
  }

  async function refreshToken(request) {
    const refresh = session.refreshToken;
    const body = await requestToken({ grant_type: "refresh_token", refresh_token: refresh });
    if (request !== generation) return false;
    remember(body, refresh);
    return true;
  }

  async function loadLiked() {
    if (busy || !session) return;
    const request = generation;
    busy = true;
    status = "";
    render();
    const url = "https://api.spotify.com/v1/me/tracks?" + new URLSearchParams({ limit: "20", offset: String(offset) });
    const getTracks = () => fetch(url, {
      headers: { Authorization: "Bearer " + session.accessToken },
      signal: AbortSignal.timeout(12000),
    });
    try {
      if (Date.now() + 30000 >= session.expiresAt && !(await refreshToken(request))) return;
      let response = await getTracks();
      if (request !== generation) return;
      if (response.status === 401) {
        if (!(await refreshToken(request))) return;
        response = await getTracks();
      }
      if (response.status === 403) throw new Error("Spotify did not grant library access. Check the app's allowed users in Developer Dashboard.");
      if (response.status === 429) throw new Error("Spotify is temporarily limiting requests. Wait a bit and retry.");
      if (!response.ok) throw new Error("Could not load Liked Songs. Try again or reconnect.");
      const page = await response.json();
      if (request !== generation) return;
      for (const { track } of page.items) {
        if (track?.is_local || !validTrack.test(track?.id || "")) continue;
        const artists = (track.artists || []).map(artist => artist.name).filter(Boolean).join(", ");
        tracks.push({ id: track.id, type: "track", saved: true,
          name: [track.name || "Saved track", artists].filter(Boolean).join(" · ") });
      }
      offset += page.items.length;
      hasMore = !!page.next && page.items.length > 0;
    } catch (error) {
      if (request === generation) status = error.message || "Could not load Liked Songs.";
    } finally {
      if (request === generation) {
        busy = false;
        render();
      }
    }
  }

  ui.client.value = clientId;
  ui.redirect.textContent = (location.hostname === "localhost" ? origin.replace("localhost", "127.0.0.1") : origin) + "/spotify/callback";
  ui.config.open = !clientId;
  $("#spotify-client-form").addEventListener("submit", event => {
    event.preventDefault();
    const next = ui.client.value.trim();
    if (!validClient.test(next)) {
      status = "Enter the 32-character Client ID from your Spotify developer app.";
      render();
      return;
    }
    if (clientId !== next) disconnect();
    clientId = next;
    localStorage.setItem(clientKey, clientId);
    status = "";
    ui.config.open = false;
    render();
  });
  ui.connect.addEventListener("click", connect);
  ui.disconnect.addEventListener("click", disconnect);
  ui.cancel.addEventListener("click", () => {
    finishAuth();
    status = "Spotify connection cancelled.";
    render();
  });
  ui.next.addEventListener("click", loadLiked);
  ui.retry.addEventListener("click", loadLiked);
  window.spotifyLibrary = { disconnect };
  render();
  if (session) loadLiked();
})();
