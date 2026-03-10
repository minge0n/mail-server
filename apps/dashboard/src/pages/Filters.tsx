import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
  Divider,
  FormControl,
  FormLabel,
  Heading,
  HStack,
  NumberDecrementStepper,
  NumberIncrementStepper,
  NumberInput,
  NumberInputField,
  NumberInputStepper,
  Slider,
  SliderFilledTrack,
  SliderThumb,
  SliderTrack,
  Spinner,
  Switch,
  Text,
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useConfigNamespace, useUpdateConfig } from "@/api/hooks/useConfig";
import { semanticTokens } from "@/styles/themes.css";

interface FilterConfig {
  name: string;
  enabled: boolean;
  weight: number;
}

function getConfigValue(
  entries: Array<{ key: string; value: unknown }> | undefined,
  key: string,
  fallback: unknown = "",
): unknown {
  const entry = entries?.find((e) => e.key === key);
  return entry?.value ?? fallback;
}

export default function Filters() {
  const { t } = useTranslation();
  const toast = useToast();
  const updateConfig = useUpdateConfig();

  const { data: filterConfig, isLoading, isError } = useConfigNamespace("filter");

  const [filters, setFilters] = useState<FilterConfig[]>([]);
  const [spamThreshold, setSpamThreshold] = useState("5.0");
  const [quarantineThreshold, setQuarantineThreshold] = useState("3.0");

  useEffect(() => {
    if (filterConfig) {
      const rawFilters = getConfigValue(filterConfig, "filters", []);
      if (Array.isArray(rawFilters)) {
        setFilters(
          rawFilters.map((f: Record<string, unknown>) => ({
            name: String(f.name ?? ""),
            enabled: Boolean(f.enabled ?? true),
            weight: Number(f.weight ?? 1.0),
          })),
        );
      }
      setSpamThreshold(String(getConfigValue(filterConfig, "spam_threshold", "5.0")));
      setQuarantineThreshold(String(getConfigValue(filterConfig, "quarantine_threshold", "3.0")));
    }
  }, [filterConfig]);

  const showSuccess = useCallback(() => {
    toast({
      title: t("filters.saved"),
      status: "success",
      duration: 3000,
      isClosable: true,
    });
  }, [toast, t]);

  const showError = useCallback(() => {
    toast({
      title: t("common.error"),
      status: "error",
      duration: 3000,
    });
  }, [toast, t]);

  const toggleFilter = (index: number) => {
    setFilters((prev) => prev.map((f, i) => (i === index ? { ...f, enabled: !f.enabled } : f)));
  };

  const setFilterWeight = (index: number, weight: number) => {
    setFilters((prev) => prev.map((f, i) => (i === index ? { ...f, weight } : f)));
  };

  const saveFilters = () => {
    updateConfig.mutate(
      { namespace: "filter", key: "filters", value: filters },
      { onSuccess: showSuccess, onError: showError },
    );
  };

  const saveThresholds = () => {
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
    ])
      .then(showSuccess)
      .catch(showError);
  };

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner size="xl" />
      </Center>
    );
  }

  if (isError) {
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
        {t("filters.title")}
      </Heading>

      <VStack spacing={8} align="stretch">
        {/* Filter List */}
        <Box
          bg={semanticTokens.color.bg.surface}
          p={6}
          borderRadius="lg"
          boxShadow="sm"
          borderWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
        >
          <Heading size="md" mb={4}>
            {t("filters.filterList")}
          </Heading>
          <VStack spacing={4} align="stretch">
            {filters.length === 0 && (
              <Text color={semanticTokens.color.text.muted}>{t("filters.noFilters")}</Text>
            )}
            {filters.map((filter, index) => (
              <Box key={filter.name} p={4} borderWidth="1px" borderRadius="md">
                <HStack justify="space-between" mb={3}>
                  <HStack spacing={3}>
                    <Text fontWeight="semibold">{filter.name}</Text>
                    <Badge colorScheme={filter.enabled ? "green" : "gray"}>
                      {filter.enabled ? t("filters.enabled") : t("filters.disabled")}
                    </Badge>
                  </HStack>
                  <Switch
                    isChecked={filter.enabled}
                    onChange={() => toggleFilter(index)}
                    colorScheme="brand"
                  />
                </HStack>
                <HStack spacing={4}>
                  <Text fontSize="sm" minW="60px">
                    {t("filters.weight")}: {filter.weight.toFixed(1)}
                  </Text>
                  <Slider
                    value={filter.weight}
                    onChange={(val) => setFilterWeight(index, val)}
                    min={0}
                    max={10}
                    step={0.1}
                    flex={1}
                  >
                    <SliderTrack>
                      <SliderFilledTrack bg="brand.500" />
                    </SliderTrack>
                    <SliderThumb />
                  </Slider>
                </HStack>
              </Box>
            ))}
          </VStack>
          {filters.length > 0 && (
            <Button
              colorScheme="brand"
              mt={4}
              onClick={saveFilters}
              isLoading={updateConfig.isPending}
            >
              {t("filters.saveFilters")}
            </Button>
          )}
        </Box>

        <Divider />

        {/* Threshold Settings */}
        <Box
          bg={semanticTokens.color.bg.surface}
          p={6}
          borderRadius="lg"
          boxShadow="sm"
          borderWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
        >
          <Heading size="md" mb={4}>
            {t("filters.thresholds")}
          </Heading>
          <VStack spacing={4} align="stretch">
            <FormControl>
              <FormLabel>{t("filters.spamThreshold")}</FormLabel>
              <NumberInput
                value={spamThreshold}
                onChange={setSpamThreshold}
                min={0}
                max={100}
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
              <FormLabel>{t("filters.quarantineThreshold")}</FormLabel>
              <NumberInput
                value={quarantineThreshold}
                onChange={setQuarantineThreshold}
                min={0}
                max={100}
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
              onClick={saveThresholds}
              isLoading={updateConfig.isPending}
              alignSelf="flex-start"
            >
              {t("filters.saveThresholds")}
            </Button>
          </VStack>
        </Box>
      </VStack>
    </Box>
  );
}
