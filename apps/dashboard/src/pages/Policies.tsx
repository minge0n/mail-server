import { useState } from "react";
import {
  Box,
  Heading,
  Button,
  Table,
  Thead,
  Tbody,
  Tr,
  Th,
  Td,
  Badge,
  Spinner,
  Center,
  Alert,
  AlertIcon,
  HStack,
  VStack,
  Text,
  Input,
  Textarea,
  FormControl,
  FormLabel,
  Select,
  useToast,
  useDisclosure,
  Modal,
  ModalOverlay,
  ModalContent,
  ModalHeader,
  ModalBody,
  ModalFooter,
  Divider,
  Code,
  Tabs,
  TabList,
  TabPanels,
  Tab,
  TabPanel,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import {
  usePolicies,
  useCreatePolicy,
  type Policy,
  type PolicyStatement,
} from "@/api/hooks/useRbac";

const ALL_ACTIONS = [
  "users:create",
  "users:read",
  "users:update",
  "users:delete",
  "users:list",
  "domains:create",
  "domains:read",
  "domains:update",
  "domains:delete",
  "domains:list",
  "config:read",
  "config:update",
  "mailbox:create",
  "mailbox:delete",
  "mailbox:update",
  "mailbox:list",
  "apikey:create",
  "apikey:revoke",
  "apikey:list",
  "apikey:admin",
  "mail:read",
  "mail:send",
  "mail:manage",
  "mail:delegate",
];

interface StatementForm {
  effect: "allow" | "deny";
  actions: string[];
  resources: string[];
}

const emptyStatement: StatementForm = {
  effect: "allow",
  actions: [],
  resources: ["*"],
};

export default function Policies() {
  const { t } = useTranslation();
  const toast = useToast();

  const { data: policies, isLoading, isError } = usePolicies();
  const createPolicy = useCreatePolicy();

  const {
    isOpen: isCreateOpen,
    onOpen: onCreateOpen,
    onClose: onCreateClose,
  } = useDisclosure();
  const {
    isOpen: isDetailOpen,
    onOpen: onDetailOpen,
    onClose: onDetailClose,
  } = useDisclosure();

  const [selectedPolicy, setSelectedPolicy] = useState<Policy | null>(null);

  // Create form
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [statements, setStatements] = useState<StatementForm[]>([
    { ...emptyStatement },
  ]);
  const [useJsonMode, setUseJsonMode] = useState(false);
  const [jsonInput, setJsonInput] = useState("[]");

  const addStatement = () => {
    setStatements((prev) => [...prev, { ...emptyStatement }]);
  };

  const removeStatement = (index: number) => {
    setStatements((prev) => prev.filter((_, i) => i !== index));
  };

  const updateStatement = (
    index: number,
    field: keyof StatementForm,
    value: unknown,
  ) => {
    setStatements((prev) =>
      prev.map((s, i) => (i === index ? { ...s, [field]: value } : s)),
    );
  };

  const handleCreate = () => {
    let finalStatements: PolicyStatement[];

    if (useJsonMode) {
      try {
        finalStatements = JSON.parse(jsonInput);
      } catch {
        toast({
          title: t("policies.invalidJson"),
          status: "error",
          duration: 3000,
        });
        return;
      }
    } else {
      finalStatements = statements.map((s) => ({
        effect: s.effect,
        actions: s.actions,
        resources: s.resources,
      }));
    }

    createPolicy.mutate(
      {
        name: newName,
        description: newDescription,
        statements: finalStatements,
      },
      {
        onSuccess: () => {
          toast({
            title: t("policies.created"),
            status: "success",
            duration: 3000,
          });
          setNewName("");
          setNewDescription("");
          setStatements([{ ...emptyStatement }]);
          setJsonInput("[]");
          onCreateClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const openDetail = (policy: Policy) => {
    setSelectedPolicy(policy);
    onDetailOpen();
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
      <HStack justify="space-between" mb={6}>
        <Heading size="lg">{t("policies.title")}</Heading>
        <Button colorScheme="brand" onClick={onCreateOpen}>
          {t("policies.create")}
        </Button>
      </HStack>

      <Box bg="white" borderRadius="lg" boxShadow="sm" overflowX="auto">
        <Table>
          <Thead>
            <Tr>
              <Th>{t("policies.name")}</Th>
              <Th>{t("policies.description")}</Th>
              <Th>{t("policies.system")}</Th>
              <Th>{t("policies.roleCount")}</Th>
              <Th>{t("policies.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {policies?.map((policy) => (
              <Tr key={policy.id}>
                <Td fontWeight="medium">{policy.name}</Td>
                <Td fontSize="sm" color="gray.600" maxW="300px" isTruncated>
                  {policy.description}
                </Td>
                <Td>
                  {policy.is_system && (
                    <Badge colorScheme="purple">
                      {t("policies.systemBadge")}
                    </Badge>
                  )}
                </Td>
                <Td>{policy.role_count}</Td>
                <Td>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => openDetail(policy)}
                  >
                    {t("policies.detail")}
                  </Button>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

      {/* Create Policy Modal */}
      <Modal isOpen={isCreateOpen} onClose={onCreateClose} size="xl">
        <ModalOverlay />
        <ModalContent maxW="700px">
          <ModalHeader>{t("policies.create")}</ModalHeader>
          <ModalBody>
            <VStack spacing={4}>
              <FormControl isRequired>
                <FormLabel>{t("policies.name")}</FormLabel>
                <Input
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                />
              </FormControl>
              <FormControl>
                <FormLabel>{t("policies.description")}</FormLabel>
                <Input
                  value={newDescription}
                  onChange={(e) => setNewDescription(e.target.value)}
                />
              </FormControl>

              <Divider />

              <Tabs
                index={useJsonMode ? 1 : 0}
                onChange={(idx) => setUseJsonMode(idx === 1)}
                w="full"
              >
                <TabList>
                  <Tab>{t("policies.guidedMode")}</Tab>
                  <Tab>{t("policies.jsonMode")}</Tab>
                </TabList>
                <TabPanels>
                  {/* Guided Mode */}
                  <TabPanel px={0}>
                    <VStack spacing={4} align="stretch">
                      {statements.map((stmt, stmtIndex) => (
                        <Box
                          key={`stmt-${stmtIndex}-${stmt.effect}`}
                          p={4}
                          borderWidth="1px"
                          borderRadius="md"
                        >
                          <HStack justify="space-between" mb={3}>
                            <Text fontWeight="semibold">
                              {t("policies.statement")} {stmtIndex + 1}
                            </Text>
                            {statements.length > 1 && (
                              <Button
                                size="xs"
                                colorScheme="red"
                                variant="ghost"
                                onClick={() => removeStatement(stmtIndex)}
                              >
                                {t("common.delete")}
                              </Button>
                            )}
                          </HStack>
                          <VStack spacing={3}>
                            <FormControl>
                              <FormLabel fontSize="sm">
                                {t("policies.effect")}
                              </FormLabel>
                              <Select
                                value={stmt.effect}
                                onChange={(e) =>
                                  updateStatement(
                                    stmtIndex,
                                    "effect",
                                    e.target.value,
                                  )
                                }
                              >
                                <option value="allow">
                                  {t("policies.allow")}
                                </option>
                                <option value="deny">
                                  {t("policies.deny")}
                                </option>
                              </Select>
                            </FormControl>
                            <FormControl>
                              <FormLabel fontSize="sm">
                                {t("policies.actionsLabel")}
                              </FormLabel>
                              <Select
                                placeholder={t("policies.selectAction")}
                                onChange={(e) => {
                                  const action = e.target.value;
                                  if (
                                    action &&
                                    !stmt.actions.includes(action)
                                  ) {
                                    updateStatement(stmtIndex, "actions", [
                                      ...stmt.actions,
                                      action,
                                    ]);
                                  }
                                  e.target.value = "";
                                }}
                              >
                                {ALL_ACTIONS.map((a) => (
                                  <option key={a} value={a}>
                                    {a}
                                  </option>
                                ))}
                              </Select>
                              <HStack mt={2} flexWrap="wrap" spacing={1}>
                                {stmt.actions.map((action) => (
                                  <Badge
                                    key={action}
                                    colorScheme="blue"
                                    cursor="pointer"
                                    onClick={() =>
                                      updateStatement(
                                        stmtIndex,
                                        "actions",
                                        stmt.actions.filter(
                                          (a) => a !== action,
                                        ),
                                      )
                                    }
                                  >
                                    {action} ×
                                  </Badge>
                                ))}
                              </HStack>
                            </FormControl>
                            <FormControl>
                              <FormLabel fontSize="sm">
                                {t("policies.resources")}
                              </FormLabel>
                              <Input
                                value={stmt.resources.join(", ")}
                                 onChange={(e) =>
                                  updateStatement(
                                    stmtIndex,
                                    "resources",
                                    e.target.value
                                      .split(",")
                                      .map((s) => s.trim())
                                      .filter(Boolean),
                                  )
                                }
                                placeholder="*, mailbox:*, domain:example.com"
                              />
                            </FormControl>
                          </VStack>
                        </Box>
                      ))}
                      <Button
                        variant="outline"
                        onClick={addStatement}
                        alignSelf="flex-start"
                      >
                        {t("policies.addStatement")}
                      </Button>
                    </VStack>
                  </TabPanel>

                  {/* JSON Mode */}
                  <TabPanel px={0}>
                    <Textarea
                      value={jsonInput}
                      onChange={(e) => setJsonInput(e.target.value)}
                      fontFamily="mono"
                      fontSize="sm"
                      minH="200px"
                      placeholder='[{"effect":"allow","actions":["users:read"],"resources":["*"]}]'
                    />
                  </TabPanel>
                </TabPanels>
              </Tabs>
            </VStack>
          </ModalBody>
          <ModalFooter>
            <Button mr={3} onClick={onCreateClose}>
              {t("common.cancel")}
            </Button>
            <Button
              colorScheme="brand"
              onClick={handleCreate}
              isLoading={createPolicy.isPending}
              isDisabled={!newName}
            >
              {t("common.create")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      {/* Policy Detail Modal */}
      {selectedPolicy && (
        <Modal isOpen={isDetailOpen} onClose={onDetailClose} size="xl">
          <ModalOverlay />
          <ModalContent>
            <ModalHeader>
              <HStack>
                <Text>{selectedPolicy.name}</Text>
                {selectedPolicy.is_system && (
                  <Badge colorScheme="purple">
                    {t("policies.systemBadge")}
                  </Badge>
                )}
              </HStack>
            </ModalHeader>
            <ModalBody>
              <VStack align="stretch" spacing={4}>
                <Text fontSize="sm" color="gray.600">
                  {selectedPolicy.description}
                </Text>
                <Divider />
                <Heading size="sm">{t("policies.statements")}</Heading>
                {selectedPolicy.statements.map((stmt) => (
                  <Box
                    key={`${stmt.effect}-${stmt.actions.join(",")}`}
                    p={4}
                    borderWidth="1px"
                    borderRadius="md"
                    bg={stmt.effect === "allow" ? "green.50" : "red.50"}
                  >
                    <HStack mb={2}>
                      <Badge
                        colorScheme={
                          stmt.effect === "allow" ? "green" : "red"
                        }
                      >
                        {stmt.effect.toUpperCase()}
                      </Badge>
                    </HStack>
                    <VStack align="start" spacing={1}>
                      <Text fontSize="sm" fontWeight="medium">
                        {t("policies.actionsLabel")}:
                      </Text>
                      <HStack flexWrap="wrap" spacing={1}>
                        {stmt.actions.map((action) => (
                          <Badge key={action} fontSize="xs">
                            {action}
                          </Badge>
                        ))}
                      </HStack>
                      <Text fontSize="sm" fontWeight="medium" mt={1}>
                        {t("policies.resources")}:
                      </Text>
                      <HStack flexWrap="wrap" spacing={1}>
                        {stmt.resources.map((resource) => (
                          <Code key={resource} fontSize="xs">
                            {resource}
                          </Code>
                        ))}
                      </HStack>
                    </VStack>
                  </Box>
                ))}
              </VStack>
            </ModalBody>
            <ModalFooter>
              <Button onClick={onDetailClose}>{t("common.close")}</Button>
            </ModalFooter>
          </ModalContent>
        </Modal>
      )}
    </Box>
  );
}
