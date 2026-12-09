declare global {
  namespace NodeJS {
    interface ProcessEnv {
      /** Backend base URL, read on the server only. Required. */
      readonly BACKEND_URL: string
    }
  }
}

export {}
