import {
  Alert,
  AlertIcon,
  Box,
  Button,
  Center,
  FormControl,
  FormLabel,
  Heading,
  Input,
  VStack,
} from "@chakra-ui/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Form, useActionData, useLoaderData, useNavigation } from "react-router";
import { semanticTokens } from "@/styles/themes.css";

interface LoginActionData {
  error?: string;
}

interface LoginLoaderData {
  redirectTo?: string;
}

export default function Login(): JSX.Element {
  const { t } = useTranslation();
  const navigation = useNavigation();
  const actionData = useActionData() as LoginActionData | undefined;
  const loaderData = useLoaderData() as LoginLoaderData | null;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const isSubmitting = navigation.state === "submitting";

  useEffect(() => {
    if (actionData !== undefined && typeof actionData.error === "string") {
      setError(actionData.error);
    }
  }, [actionData]);

  return (
    <Center h="100vh" bg={semanticTokens.color.bg.canvas}>
      <Box
        w="full"
        maxW="400px"
        p={8}
        bg={semanticTokens.color.bg.surface}
        borderRadius="lg"
        boxShadow="dark-lg"
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
      >
        <Form method="post">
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
                name="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
              />
            </FormControl>

            <FormControl isRequired>
              <FormLabel>{t("login.password")}</FormLabel>
              <Input
                name="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />
            </FormControl>

            <Input type="hidden" name="redirectTo" value={loaderData?.redirectTo ?? "/"} />

            <Button type="submit" colorScheme="brand" w="full" isLoading={isSubmitting}>
              {t("login.submit")}
            </Button>
          </VStack>
        </Form>
      </Box>
    </Center>
  );
}
