import {
  Alert,
  AlertIcon,
  Box,
  Button,
  Center,
  Divider,
  FormControl,
  FormLabel,
  Heading,
  NumberDecrementStepper,
  NumberIncrementStepper,
  NumberInput,
  NumberInputField,
  NumberInputStepper,
  Radio,
  RadioGroup,
  Spinner,
  Stack,
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useConfigNamespace, useUpdateConfig } from "@/api/hooks/useConfig";
import { semanticTokens } from "@/styles/themes.css";

function getConfigValue(
  entries: Array<{ key: string; value: unknown }> | undefined,
  key: string,
  fallback: unknown = "",
): unknown {
  const entry = entries?.find((e) => e.key === key);
  return entry?.value ?? fallback;
}

export default function Settings() {
  const { t } = useTranslation();
  const toast = useToast();
  const updateConfig = useUpdateConfig();

  const {
    data: serverConfig,
    isLoading: serverLoading,
    isError: serverError,
  } = useConfigNamespace("server");
  const {
    data: filterConfig,
    isLoading: filterLoading,
    isError: filterError,
  } = useConfigNamespace("filter");

  const [serverMode, setServerMode] = useState("both");
  const [maxMessageSize, setMaxMessageSize] = useState("26214400");
  const [maxRecipients, setMaxRecipients] = useState("100");
  const [spamThreshold, setSpamThreshold] = useState("5.0");
  const [quarantineThreshold, setQuarantineThreshold] = useState("3.0");

  useEffect(() => {
    if (serverConfig) {
      setServerMode(String(getConfigValue(serverConfig, "mode", "both")));
      setMaxMessageSize(String(getConfigValue(serverConfig, "max_message_size", "26214400")));
      setMaxRecipients(String(getConfigValue(serverConfig, "max_recipients", "100")));
    }
  }, [serverConfig]);

  useEffect(() => {
    if (filterConfig) {
      setSpamThreshold(String(getConfigValue(filterConfig, "spam_threshold", "5.0")));
      setQuarantineThreshold(String(getConfigValue(filterConfig, "quarantine_threshold", "3.0")));
    }
  }, [filterConfig]);

  const showSuccess = useCallback(() => {
    toast({
      title: t("settings.saved"),
      status: "success",
      duration: 3000,
      isClosable: true,
    });
  }, [toast, t]);

  const saveServerMode = () => {
    updateConfig.mutate(
      { namespace: "server", key: "mode", value: serverMode },
      { onSuccess: showSuccess },
    );
  };

  const saveMailSettings = () => {
    Promise.all([
      updateConfig.mutateAsync({
        namespace: "server",
        key: "max_message_size",
        value: Number(maxMessageSize),
      }),
      updateConfig.mutateAsync({
        namespace: "server",
        key: "max_recipients",
        value: Number(maxRecipients),
      }),
    ]).then(showSuccess);
  };

  const saveFilterSettings = () => {
    Promise.all([
      updateConfig.mutateAsync({
        namespace: "filter",
        key: "spam_threshold",
        value: Number(spamThreshold),
      }),
      updateConfig.mutateAsync({
        namespace: "filter",
        key: "quarantine_threshold",
        value: Number(quarantineThreshold),
      }),
    ]).then(showSuccess);
  };

  if (serverLoading || filterLoading) {
    return (
      <Center py={10}>
        <Spinner size="xl" />
      </Center>
    );
  }

  if (serverError || filterError) {
    return (
      <Alert status="error" borderRadius="md">
        <AlertIcon />
        {t("common.error")}
      </Alert>
    );
  }

  return (
    <Box>
      <Heading size="lg" mb={6}>
        {t("settings.title")}
      </Heading>

      <VStack spacing={8} align="stretch">
        {/* Server Mode */}
        <Box
          bg={semanticTokens.color.bg.surface}
          p={6}
          borderRadius="lg"
          boxShadow="sm"
          borderWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
        >
          <Heading size="md" mb={4}>
            {t("settings.serverSettings")}
          </Heading>
          <FormControl mb={4}>
            <FormLabel>{t("settings.serverMode")}</FormLabel>
            <RadioGroup value={serverMode} onChange={setServerMode}>
              <Stack direction="row" spacing={6}>
                <Radio value="inbound-only">{t("settings.inboundOnly")}</Radio>
                <Radio value="outbound-only">{t("settings.outboundOnly")}</Radio>
                <Radio value="both">{t("settings.both")}</Radio>
              </Stack>
            </RadioGroup>
          </FormControl>
          <Button colorScheme="brand" onClick={saveServerMode} isLoading={updateConfig.isPending}>
            {t("settings.save")}
          </Button>
        </Box>

        <Divider />

        {/* Mail Settings */}
        <Box
          bg={semanticTokens.color.bg.surface}
          p={6}
          borderRadius="lg"
          boxShadow="sm"
          borderWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
        >
          <Heading size="md" mb={4}>
            {t("settings.mailSettings")}
          </Heading>
          <VStack spacing={4} align="stretch">
            <FormControl>
              <FormLabel>{t("settings.maxMessageSize")}</FormLabel>
              <NumberInput value={maxMessageSize} onChange={setMaxMessageSize} min={0}>
                <NumberInputField />
                <NumberInputStepper>
                  <NumberIncrementStepper />
                  <NumberDecrementStepper />
                </NumberInputStepper>
              </NumberInput>
            </FormControl>
            <FormControl>
              <FormLabel>{t("settings.maxRecipients")}</FormLabel>
              <NumberInput value={maxRecipients} onChange={setMaxRecipients} min={1}>
                <NumberInputField />
                <NumberInputStepper>
                  <NumberIncrementStepper />
                  <NumberDecrementStepper />
                </NumberInputStepper>
              </NumberInput>
            </FormControl>
            <Button
              colorScheme="brand"
              onClick={saveMailSettings}
              isLoading={updateConfig.isPending}
              alignSelf="flex-start"
            >
              {t("settings.save")}
            </Button>
          </VStack>
        </Box>

        <Divider />

        {/* Filter Settings */}
        <Box
          bg={semanticTokens.color.bg.surface}
          p={6}
          borderRadius="lg"
          boxShadow="sm"
          borderWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
        >
          <Heading size="md" mb={4}>
            {t("settings.filterSettings")}
          </Heading>
          <VStack spacing={4} align="stretch">
            <FormControl>
              <FormLabel>{t("settings.spamThreshold")}</FormLabel>
              <NumberInput
                value={spamThreshold}
                onChange={setSpamThreshold}
                min={0}
                step={0.1}
                precision={1}
              >
                <NumberInputField />
                <NumberInputStepper>
                  <NumberIncrementStepper />
                  <NumberDecrementStepper />
                </NumberInputStepper>
              </NumberInput>
            </FormControl>
            <FormControl>
              <FormLabel>{t("settings.quarantineThreshold")}</FormLabel>
              <NumberInput
                value={quarantineThreshold}
                onChange={setQuarantineThreshold}
                min={0}
                step={0.1}
                precision={1}
              >
                <NumberInputField />
                <NumberInputStepper>
                  <NumberIncrementStepper />
                  <NumberDecrementStepper />
                </NumberInputStepper>
              </NumberInput>
            </FormControl>
            <Button
              colorScheme="brand"
              onClick={saveFilterSettings}
              isLoading={updateConfig.isPending}
              alignSelf="flex-start"
            >
              {t("settings.save")}
            </Button>
          </VStack>
        </Box>
      </VStack>
    </Box>
  );
}
