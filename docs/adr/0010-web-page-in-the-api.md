# 10. The API serves the web page

Status: accepted, 25 December 2026

**Decision:** the web page is written in React and TypeScript and built with Vite. The Docker build makes plain files from it, and the API serves them. The page and the API share one address.

**Why:** one image and one container are easier to run, publish and roll back. The page and the API always have the same version. With one address, the browser needs no extra permission (CORS) to call the API. The font is one of our own files, so visitors do not send a request to a font service.

**Other options:**

- A separate web server for the page: useful with many visitors, but one more service to run.
- A page made by Python, for example with Streamlit: faster to write, but less control over the design and slower on a phone.

**Cost:** the project now also needs Node to build the page, and CI has one more job. If the API is down, the page is down too.
