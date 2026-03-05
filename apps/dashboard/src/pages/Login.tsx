import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import {
  Box,
  Button,
  Center,
  FormControl,
  FormLabel,
  Heading,
  Input,
  VStack,
  Alert,
  AlertIcon,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useLogin, silentRefresh } from "@/api/hooks/useAuth";

export default function Login() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const login = useLogin();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    silentRefresh().then((ok) => {
      if (ok) {
        navigate("/", { replace: true });
      } else {
        setChecking(false);
      }
    });
  }, [navigate]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    login.mutate(
      { username, password },
      {
        onSuccess: () => navigate("/", { replace: true }),
        onError: () => setError(t("login.error")),
      },
    );
  };

  if (checking) {
    return <Center h="100vh" />;
  }

  return (
    <Center h="100vh" bg="gray.50">
      <Box
        w="full"
        maxW="400px"
        p={8}
        bg="white"
        borderRadius="lg"
        boxShadow="md"
      >
        <form onSubmit={handleSubmit}>
          <VStack spacing={5}>
            <Heading size="lg">{t("login.title")}</Heading>

            {error && (
              <Alert status="error" borderRadius="md">
                <AlertIcon />
                {error}
              </Alert>
            )}

            <FormControl isRequired>
              <FormLabel>{t("login.username")}</FormLabel>
              <Input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
              />
            </FormControl>

            <FormControl isRequired>
              <FormLabel>{t("login.password")}</FormLabel>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />
            </FormControl>

            <Button
              type="submit"
              colorScheme="brand"
              w="full"
              isLoading={login.isPending}
            >
              {t("login.submit")}
            </Button>
          </VStack>
        </form>
      </Box>
    </Center>
  );
}
