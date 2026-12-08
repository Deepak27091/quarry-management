// Set to your deployed Render backend URL (no trailing slash), e.g.:
//   window.TEJA_API_URL = "https://teja-quarry-api.onrender.com";
// Leave empty ("") for local / same-origin hosting.


// window.TEJA_API_URL = "";


window.TEJA_API_URL = (
  location.hostname === "127.0.0.1" ||
  location.hostname === "localhost" ||
  location.hostname.endsWith(".onrender.com")
) ? "" : "https://tenaxx-quarry-api.onrender.com";