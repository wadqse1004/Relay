import React from "react";
import ReactDOM from "react-dom/client";
import { RouterProvider } from "react-router-dom";

import AuthProvider from "./contexts/AuthProvider";
import PresenceProvider from "./contexts/PresenceProvider";
import ThemeProvider from "./contexts/ThemeProvider";
import { router } from "./router";

import "/index.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ThemeProvider>
      <AuthProvider>
        <PresenceProvider>
          <RouterProvider router={router} />
        </PresenceProvider>
      </AuthProvider>
    </ThemeProvider>
  </React.StrictMode>
);
