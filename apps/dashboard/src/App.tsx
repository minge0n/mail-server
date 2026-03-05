import { Routes, Route, Navigate } from "react-router-dom";
import Layout from "@/components/Layout";
import AuthGuard from "@/components/AuthGuard";
import Login from "@/pages/Login";
import Dashboard from "@/pages/Dashboard";
import Settings from "@/pages/Settings";
import Profile from "@/pages/Profile";
import Domains from "@/pages/Domains";
import Users from "@/pages/Users";
import Mailboxes from "@/pages/Mailboxes";
import Aliases from "@/pages/Aliases";
import Filters from "@/pages/Filters";
import Queue from "@/pages/Queue";
import Roles from "@/pages/Roles";
import Policies from "@/pages/Policies";
import RbacSimulator from "@/pages/RbacSimulator";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        path="/*"
        element={
          <AuthGuard>
            <Layout>
              <Routes>
                <Route path="/" element={<Dashboard />} />
                <Route path="/domains" element={<Domains />} />
                <Route path="/users" element={<Users />} />
                <Route path="/mailboxes" element={<Mailboxes />} />
                <Route path="/aliases" element={<Aliases />} />
                <Route path="/filters" element={<Filters />} />
                <Route path="/queue" element={<Queue />} />
                <Route path="/roles" element={<Roles />} />
                <Route path="/policies" element={<Policies />} />
                <Route path="/rbac-simulator" element={<RbacSimulator />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="/profile" element={<Profile />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Layout>
          </AuthGuard>
        }
      />
    </Routes>
  );
}
