import {
  Alert,
  AlertDescription,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
  Code,
  FormControl,
  FormLabel,
  Heading,
  HStack,
  Input,
  Modal,
  ModalBody,
  ModalContent,
  ModalFooter,
  ModalHeader,
  ModalOverlay,
  Spinner,
  Tab,
  TabList,
  Table,
  TabPanel,
  TabPanels,
  Tabs,
  Tbody,
  Td,
  Text,
  Textarea,
  Th,
  Thead,
  Tr,
  useClipboard,
  useDisclosure,
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  type SamlProvider,
  type TestConfigResult,
  useCreateSamlProvider,
  useDeleteSamlProvider,
  useImportSamlMetadata,
  useSamlProviders,
  useSpMetadata,
  useTestSamlConfig,
  useUpdateSamlProvider,
} from "@/api/hooks/useSamlProviders";

export default function SamlProviders() {
  const { t } = useTranslation();
  const toast = useToast();
  const { data: providers, isLoading } = useSamlProviders();
  const createProvider = useCreateSamlProvider();
  const updateProvider = useUpdateSamlProvider();
  const deleteProvider = useDeleteSamlProvider();
  const importMetadata = useImportSamlMetadata();
  const testConfig = useTestSamlConfig();

  // Create modal state
  const createModal = useDisclosure();
  const [createName, setCreateName] = useState("");
  const [createSlug, setCreateSlug] = useState("");
  const [createIdpEntityId, setCreateIdpEntityId] = useState("");
  const [createIdpSsoUrl, setCreateIdpSsoUrl] = useState("");
  const [createIdpX509Cert, setCreateIdpX509Cert] = useState("");

  // Import modal state
  const importModal = useDisclosure();
  const [importName, setImportName] = useState("");
  const [importSlug, setImportSlug] = useState("");
  const [importXml, setImportXml] = useState("");

  // Delete confirmation
  const deleteModal = useDisclosure();
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);
  const [deleteTargetName, setDeleteTargetName] = useState("");

  // Detail / SP metadata modal
  const detailModal = useDisclosure();
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<TestConfigResult | null>(null);

  const selectedProvider = providers?.find((p) => p.id === selectedProviderId);

  const handleCreate = () => {
    createProvider.mutate(
      {
        name: createName,
        slug: createSlug,
        idp_entity_id: createIdpEntityId,
        idp_sso_url: createIdpSsoUrl,
        idp_x509_cert: createIdpX509Cert,
      },
      {
        onSuccess: () => {
          toast({
            title: t("admin.saml.created"),
            status: "success",
            duration: 3000,
          });
          createModal.onClose();
          setCreateName("");
          setCreateSlug("");
          setCreateIdpEntityId("");
          setCreateIdpSsoUrl("");
          setCreateIdpX509Cert("");
        },
        onError: (err: any) => {
          toast({
            title: err.response?.data?.detail || t("common.error"),
            status: "error",
            duration: 5000,
          });
        },
      },
    );
  };

  const handleImport = () => {
    importMetadata.mutate(
      {
        name: importName,
        slug: importSlug,
        metadata_xml: importXml,
      },
      {
        onSuccess: () => {
          toast({
            title: t("admin.saml.imported"),
            status: "success",
            duration: 3000,
          });
          importModal.onClose();
          setImportName("");
          setImportSlug("");
          setImportXml("");
        },
        onError: (err: any) => {
          toast({
            title: err.response?.data?.detail || t("common.error"),
            status: "error",
            duration: 5000,
          });
        },
      },
    );
  };

  const confirmDelete = (provider: SamlProvider) => {
    setDeleteTargetId(provider.id);
    setDeleteTargetName(provider.name);
    deleteModal.onOpen();
  };

  const handleDelete = () => {
    if (deleteTargetId) {
      deleteProvider.mutate(deleteTargetId, {
        onSuccess: () => {
          toast({
            title: t("admin.saml.deleted"),
            status: "success",
            duration: 3000,
          });
        },
        onSettled: () => {
          deleteModal.onClose();
          setDeleteTargetId(null);
        },
      });
    }
  };

  const handleToggleActive = (provider: SamlProvider) => {
    updateProvider.mutate(
      { id: provider.id, is_active: !provider.is_active },
      {
        onSuccess: () => {
          toast({
            title: t("admin.saml.updated"),
            status: "success",
            duration: 3000,
          });
        },
      },
    );
  };

  const openDetail = (provider: SamlProvider) => {
    setSelectedProviderId(provider.id);
    setTestResult(null);
    detailModal.onOpen();
  };

  const handleTestConfig = () => {
    if (selectedProviderId) {
      testConfig.mutate(selectedProviderId, {
        onSuccess: (result) => {
          setTestResult(result);
        },
        onError: (err: any) => {
          toast({
            title: err.response?.data?.detail || t("common.error"),
            status: "error",
            duration: 5000,
          });
        },
      });
    }
  };

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner size="lg" />
      </Center>
    );
  }

  return (
    <Box>
      <HStack justify="space-between" mb={4}>
        <Heading size="lg">{t("admin.saml.title")}</Heading>
        <HStack>
          <Button colorScheme="blue" variant="outline" onClick={importModal.onOpen}>
            {t("admin.saml.importMetadata")}
          </Button>
          <Button colorScheme="brand" onClick={createModal.onOpen}>
            {t("admin.saml.create")}
          </Button>
        </HStack>
      </HStack>

      {/* Provider list */}
      <Box bg="white" borderRadius="md" boxShadow="sm" overflowX="auto">
        <Table>
          <Thead>
            <Tr>
              <Th>{t("admin.saml.name")}</Th>
              <Th>{t("admin.saml.slug")}</Th>
              <Th>{t("admin.saml.idpEntityId")}</Th>
              <Th>{t("admin.saml.status")}</Th>
              <Th>{t("admin.saml.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {providers?.length === 0 && (
              <Tr>
                <Td colSpan={5} textAlign="center" color="gray.500" py={8}>
                  {t("admin.saml.noProviders")}
                </Td>
              </Tr>
            )}
            {providers?.map((provider) => (
              <Tr key={provider.id}>
                <Td fontWeight="medium" fontSize="sm">
                  {provider.name}
                </Td>
                <Td>
                  <Code fontSize="xs">{provider.slug}</Code>
                </Td>
                <Td fontSize="xs" maxW="250px" isTruncated>
                  {provider.idp_entity_id}
                </Td>
                <Td>
                  <Badge colorScheme={provider.is_active ? "green" : "gray"} fontSize="2xs">
                    {provider.is_active ? t("admin.saml.active") : t("admin.saml.inactive")}
                  </Badge>
                </Td>
                <Td>
                  <HStack spacing={2}>
                    <Button size="xs" variant="outline" onClick={() => openDetail(provider)}>
                      {t("admin.saml.detail")}
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => handleToggleActive(provider)}
                    >
                      {provider.is_active ? t("admin.saml.deactivate") : t("admin.saml.activate")}
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      colorScheme="red"
                      onClick={() => confirmDelete(provider)}
                    >
                      {t("common.delete")}
                    </Button>
                  </HStack>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

      {/* Create modal */}
      <Modal isOpen={createModal.isOpen} onClose={createModal.onClose} size="lg">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("admin.saml.create")}</ModalHeader>
          <ModalBody>
            <VStack spacing={3} align="stretch">
              <FormControl isRequired>
                <FormLabel>{t("admin.saml.name")}</FormLabel>
                <Input
                  value={createName}
                  onChange={(e) => setCreateName(e.target.value)}
                  placeholder="Okta Production"
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("admin.saml.slug")}</FormLabel>
                <Input
                  value={createSlug}
                  onChange={(e) => setCreateSlug(e.target.value)}
                  placeholder="okta-prod"
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("admin.saml.idpEntityId")}</FormLabel>
                <Input
                  value={createIdpEntityId}
                  onChange={(e) => setCreateIdpEntityId(e.target.value)}
                  placeholder="https://idp.example.com/entity"
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("admin.saml.idpSsoUrl")}</FormLabel>
                <Input
                  value={createIdpSsoUrl}
                  onChange={(e) => setCreateIdpSsoUrl(e.target.value)}
                  placeholder="https://idp.example.com/sso"
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("admin.saml.idpX509Cert")}</FormLabel>
                <Textarea
                  value={createIdpX509Cert}
                  onChange={(e) => setCreateIdpX509Cert(e.target.value)}
                  placeholder="MIIDp..."
                  rows={4}
                  fontFamily="mono"
                  fontSize="xs"
                />
              </FormControl>
            </VStack>
          </ModalBody>
          <ModalFooter>
            <Button mr={2} onClick={createModal.onClose}>
              {t("common.cancel")}
            </Button>
            <Button
              colorScheme="brand"
              onClick={handleCreate}
              isLoading={createProvider.isPending}
              isDisabled={
                !createName ||
                !createSlug ||
                !createIdpEntityId ||
                !createIdpSsoUrl ||
                !createIdpX509Cert
              }
            >
              {t("common.create")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      {/* Import metadata modal */}
      <Modal isOpen={importModal.isOpen} onClose={importModal.onClose} size="lg">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("admin.saml.importMetadata")}</ModalHeader>
          <ModalBody>
            <VStack spacing={3} align="stretch">
              <FormControl isRequired>
                <FormLabel>{t("admin.saml.name")}</FormLabel>
                <Input
                  value={importName}
                  onChange={(e) => setImportName(e.target.value)}
                  placeholder="Okta Production"
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("admin.saml.slug")}</FormLabel>
                <Input
                  value={importSlug}
                  onChange={(e) => setImportSlug(e.target.value)}
                  placeholder="okta-prod"
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("admin.saml.metadataXml")}</FormLabel>
                <Textarea
                  value={importXml}
                  onChange={(e) => setImportXml(e.target.value)}
                  placeholder="<?xml version=..."
                  rows={10}
                  fontFamily="mono"
                  fontSize="xs"
                />
              </FormControl>
            </VStack>
          </ModalBody>
          <ModalFooter>
            <Button mr={2} onClick={importModal.onClose}>
              {t("common.cancel")}
            </Button>
            <Button
              colorScheme="brand"
              onClick={handleImport}
              isLoading={importMetadata.isPending}
              isDisabled={!importName || !importSlug || !importXml}
            >
              {t("admin.saml.importBtn")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      {/* Delete confirmation */}
      <Modal isOpen={deleteModal.isOpen} onClose={deleteModal.onClose} isCentered size="sm">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("common.delete")}</ModalHeader>
          <ModalBody>
            <Text fontSize="sm">{t("admin.saml.deleteConfirm", { name: deleteTargetName })}</Text>
          </ModalBody>
          <ModalFooter>
            <Button mr={2} onClick={deleteModal.onClose}>
              {t("common.cancel")}
            </Button>
            <Button colorScheme="red" onClick={handleDelete} isLoading={deleteProvider.isPending}>
              {t("common.delete")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      {/* Detail / Test Config modal */}
      <Modal isOpen={detailModal.isOpen} onClose={detailModal.onClose} size="xl">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{selectedProvider?.name ?? t("admin.saml.detail")}</ModalHeader>
          <ModalBody>
            {selectedProvider && (
              <Tabs>
                <TabList>
                  <Tab>{t("admin.saml.tabGeneral")}</Tab>
                  <Tab>{t("admin.saml.tabSpMetadata")}</Tab>
                  <Tab>{t("admin.saml.tabTest")}</Tab>
                </TabList>
                <TabPanels>
                  {/* General tab */}
                  <TabPanel>
                    <VStack align="stretch" spacing={2} fontSize="sm">
                      <HStack>
                        <Text fontWeight="bold" minW="140px">
                          {t("admin.saml.slug")}:
                        </Text>
                        <Code>{selectedProvider.slug}</Code>
                      </HStack>
                      <HStack>
                        <Text fontWeight="bold" minW="140px">
                          {t("admin.saml.idpEntityId")}:
                        </Text>
                        <Text wordBreak="break-all">{selectedProvider.idp_entity_id}</Text>
                      </HStack>
                      <HStack>
                        <Text fontWeight="bold" minW="140px">
                          {t("admin.saml.idpSsoUrl")}:
                        </Text>
                        <Text wordBreak="break-all">{selectedProvider.idp_sso_url}</Text>
                      </HStack>
                      <HStack>
                        <Text fontWeight="bold" minW="140px">
                          {t("admin.saml.wantAssertionsSigned")}:
                        </Text>
                        <Badge
                          colorScheme={selectedProvider.want_assertions_signed ? "green" : "gray"}
                        >
                          {selectedProvider.want_assertions_signed ? "Yes" : "No"}
                        </Badge>
                      </HStack>
                      <HStack>
                        <Text fontWeight="bold" minW="140px">
                          {t("admin.saml.authnRequestsSigned")}:
                        </Text>
                        <Badge
                          colorScheme={selectedProvider.authn_requests_signed ? "green" : "gray"}
                        >
                          {selectedProvider.authn_requests_signed ? "Yes" : "No"}
                        </Badge>
                      </HStack>
                      <HStack>
                        <Text fontWeight="bold" minW="140px">
                          {t("admin.saml.hasSpPrivateKey")}:
                        </Text>
                        <Badge colorScheme={selectedProvider.has_sp_private_key ? "green" : "gray"}>
                          {selectedProvider.has_sp_private_key ? "Yes" : "No"}
                        </Badge>
                      </HStack>
                    </VStack>
                  </TabPanel>

                  {/* SP Metadata tab */}
                  <TabPanel>
                    <SpMetadataPanel providerId={selectedProvider.id} />
                  </TabPanel>

                  {/* Test config tab */}
                  <TabPanel>
                    <VStack align="stretch" spacing={3}>
                      <Button
                        colorScheme="blue"
                        onClick={handleTestConfig}
                        isLoading={testConfig.isPending}
                        alignSelf="flex-start"
                      >
                        {t("admin.saml.runTest")}
                      </Button>

                      {testResult && (
                        <Box>
                          <Alert
                            status={testResult.valid ? "success" : "error"}
                            borderRadius="md"
                            mb={3}
                          >
                            <AlertIcon />
                            <AlertDescription>
                              {testResult.valid
                                ? t("admin.saml.testValid")
                                : t("admin.saml.testInvalid")}
                            </AlertDescription>
                          </Alert>

                          {testResult.errors.length > 0 && (
                            <Box mb={2}>
                              <Text fontWeight="bold" color="red.600" mb={1}>
                                {t("admin.saml.errors")}:
                              </Text>
                              {testResult.errors.map((err, i) => (
                                <Text key={i} fontSize="sm" color="red.600" pl={2}>
                                  - {err}
                                </Text>
                              ))}
                            </Box>
                          )}

                          {testResult.warnings.length > 0 && (
                            <Box>
                              <Text fontWeight="bold" color="orange.600" mb={1}>
                                {t("admin.saml.warnings")}:
                              </Text>
                              {testResult.warnings.map((w, i) => (
                                <Text key={i} fontSize="sm" color="orange.600" pl={2}>
                                  - {w}
                                </Text>
                              ))}
                            </Box>
                          )}
                        </Box>
                      )}
                    </VStack>
                  </TabPanel>
                </TabPanels>
              </Tabs>
            )}
          </ModalBody>
          <ModalFooter>
            <Button onClick={detailModal.onClose}>{t("common.close")}</Button>
          </ModalFooter>
        </ModalContent>
      </Modal>
    </Box>
  );
}

/** Sub-component for displaying SP metadata */
function SpMetadataPanel({ providerId }: { providerId: string }) {
  const { t } = useTranslation();
  const { data: spMeta, isLoading } = useSpMetadata(providerId);
  const { hasCopied, onCopy } = useClipboard(spMeta?.metadata_xml ?? "");

  if (isLoading) {
    return (
      <Center py={4}>
        <Spinner />
      </Center>
    );
  }

  if (!spMeta) {
    return (
      <Text color="gray.500" fontSize="sm">
        {t("admin.saml.noSpMetadata")}
      </Text>
    );
  }

  return (
    <VStack align="stretch" spacing={3}>
      <HStack fontSize="sm">
        <Text fontWeight="bold" minW="100px">
          Entity ID:
        </Text>
        <Text wordBreak="break-all">{spMeta.entity_id}</Text>
      </HStack>
      <HStack fontSize="sm">
        <Text fontWeight="bold" minW="100px">
          ACS URL:
        </Text>
        <Text wordBreak="break-all">{spMeta.acs_url || "Not configured"}</Text>
      </HStack>
      <Box>
        <HStack justify="space-between" mb={1}>
          <Text fontWeight="bold" fontSize="sm">
            {t("admin.saml.spMetadataXml")}:
          </Text>
          <Button size="xs" onClick={onCopy}>
            {hasCopied ? t("profile.copied") : t("profile.copyKey")}
          </Button>
        </HStack>
        <Code
          display="block"
          whiteSpace="pre"
          p={3}
          fontSize="xs"
          overflowX="auto"
          maxH="300px"
          borderRadius="md"
        >
          {spMeta.metadata_xml}
        </Code>
      </Box>
    </VStack>
  );
}
