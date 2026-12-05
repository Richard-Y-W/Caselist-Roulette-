# Native Google Docs setup

This setup is needed only for the **Create Google Docs** button. Downloading packets and using a Drive-for-desktop folder work without it.

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a team-maintained project.
2. Enable **Google Drive API**. The app imports Word content as native Docs through this API; it does not require Google Docs API.
3. Configure **Google Auth Platform / OAuth consent**, including the app name and support contact. Use Internal if your Workspace organization permits it and every teammate is in that organization. Otherwise use External and add teammate accounts as test users during testing.
4. Use only the scope `https://www.googleapis.com/auth/drive.file`.
5. Create an OAuth client with application type **Desktop app**, then download its JSON. A Web app client, API key, and service account JSON will not work. Desktop clients support the app's variable-port loopback callback and PKCE.
6. In Caselist Roulette, open **Connections**, upload the JSON, and click **Connect Google Drive**. Each teammate signs in to their own Google account.
7. Create a research packet and click **Create Google Docs**. Open the research folder from the returned link. Share the folder with your teammates in Drive. The app creates its own folder rather than browsing all folders in your account. Each Google account initially gets its own folder, which can be shared or moved through Drive where permitted.

Distribute the Desktop client configuration privately to team members; do not commit it. The desktop client configuration is public application metadata, not a substitute for a user's login. User refresh tokens are private and must never be distributed. The app stores user tokens only in an available OS credential store; otherwise login remains in memory. Keep the Google project accessible to a coach and future captains.

An External app in Testing can require reauthorization after seven days for Drive scopes. Follow Google's publishing and organization requirements for durable team use. School administrators may block third-party OAuth apps or need to approve them. A Google connection is not automatically authorized by installing this code.

After publishing, the app provides a message with links to both Docs. Ask ChatGPT to use those documents to draft the requested blocks. If ChatGPT cannot access Drive in that account, download the ZIP and attach both Word files. Drive access does not independently trigger ChatGPT or guarantee document-writing tools are available.

Common problems:

- `redirect_uri_mismatch`: verify your client type is Desktop app.
- `access_denied` or an app-blocked screen: check test users, consent configuration, school policy, and whether Drive API is enabled.
- `HTTP 403`: check API enablement, granted permissions, account policy, and folder access; reconnect.
- Expired credentials: reconnect Google. Existing documents remain in Drive.
- Popup blocked: allow the app's sign-in popup and retry.

References: [Desktop OAuth and PKCE](https://developers.google.com/identity/protocols/oauth2/native-app), [Drive file scopes](https://developers.google.com/workspace/drive/api/guides/api-specific-auth), [upload conversion](https://developers.google.com/workspace/drive/api/guides/manage-uploads).
