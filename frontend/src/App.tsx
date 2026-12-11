import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ToastProvider } from "./components/ui";
import { AuthProvider } from "./context/AuthContext";
import { CaregiverDashboardPage } from "./pages/CaregiverDashboardPage";
import { LoginPage } from "./pages/LoginPage";
import { PatientViewPage } from "./pages/PatientViewPage";

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<PatientViewPage />} />
            <Route path="/patient" element={<PatientViewPage />} />
            <Route path="/caregiver" element={<CaregiverDashboardPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="*" element={<Navigate to="/patient" replace />} />
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </AuthProvider>
  );
}
