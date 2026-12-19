import createClient from "openapi-fetch";
import { getInitData } from "../telegram";
import type { paths } from "./types";

// The server sees only the signed initData; there is no login of our own.
const client = createClient<paths>({ baseUrl: "" });

client.use({
  onRequest({ request }) {
    request.headers.set("Authorization", `tma ${getInitData()}`);
    return request;
  },
});

/** Typed GET/POST bound to the generated `paths`. Never hand-write request shapes. */
export const api = {
  get: client.GET,
  post: client.POST,
};
