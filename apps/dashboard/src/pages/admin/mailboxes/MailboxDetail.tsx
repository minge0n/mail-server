import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
  Checkbox,
  CheckboxGroup,
  Divider,
  FormControl,
  FormLabel,
  Heading,
  HStack,
  Input,
  NumberDecrementStepper,
  NumberIncrementStepper,
  NumberInput,
  NumberInputField,
  NumberInputStepper,
  Progress,
  Spinner,
  Tab,
  TabList,
  TabPanel,
  TabPanels,
  Tabs,
  Text,
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";
import {
  useDelegates,
  useDeleteMailbox,
  useGrantDelegate,
  useMailbox,
  useRevokeDelegate,
  useUpdateMailbox,
} from "@/api/hooks/useMailboxes";

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return `${(bytes / 1024 ** i).toFixed(1)} ${units[i]}`;
}

const typeColorMap: Record<string, string> = {
  personal: "blue",
  shared: "purple",
  system: "orange",
};

const MAIL_PERMISSIONS = ["mail:read", "mail:send", "mail:manage", "mail:delegate"];

export default function MailboxDetail() {
  const { t } = useTranslation();
  const toast = useToast();
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();

  const { data: mailbox, isLoading, isError } = useMailbox(id);
  const updateMailbox = useUpdateMailbox();
  const deleteMailbox = useDeleteMailbox();
  const { data: delegates, isLoading: delegatesLoading } = useDelegates(id);
  const grantDelegate = useGrantDelegate();
  const revokeDelegate = useRevokeDelegate();

  const [editQuota, setEditQuota] = useState("");
  const [userId, setUserId] = useState("");
  const [permissions, setPermissions] = useState<string[]>(["mail:read"]);

  const handleUpdateQuota = () => {
    if (!id) return;
    updateMailbox.mutate(
      { id, quota_bytes: Number(editQuota || mailbox?.quota_bytes || 0) },
      {
        onSuccess: () => {
          toast({ title: t("mailboxes.updated"), status: "success", duration: 3000 });
        },
      },
    );
  };

  const handleToggleActive = () => {
    if (!id || !mailbox) return;
    updateMailbox.mutate(
      { id, is_active: !mailbox.is_active },
      {
        onSuccess: () => {
          toast({ title: t("mailboxes.updated"), status: "success", duration: 3000 });
        },
      },
    );
  };

  const handleDelete = () => {
    if (!id) return;
    deleteMailbox.mutate(id, {
      onSuccess: () => {
        toast({ title: t("mailboxes.deleted"), status: "success", duration: 3000 });
        navigate("/admin/mailboxes");
      },
    });
  };

  const handleGrantDelegate = () => {
    if (!id) return;
    grantDelegate.mutate(
      { mailboxId: id, user_id: userId, permissions },
      {
        onSuccess: () => {
          setUserId("");
          setPermissions(["mail:read"]);
          toast({ title: t("mailboxes.delegateGranted"), status: "success", duration: 3000 });
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const handleRevokeDelegate = (delegateUserId: string) => {
    if (!id) return;
    revokeDelegate.mutate(
      { mailboxId: id, userId: delegateUserId },
      {
        onSuccess: () => {
          toast({ title: t("mailboxes.delegateRevoked"), status: "success", duration: 3000 });
        },
      },
    );
  };

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner size="lg" />
      </Center>
    );
  }

  if (isError || !mailbox) {
    return (
      <Alert status="error" borderRadius="md">
        <AlertIcon />
        {t("common.error")}
      </Alert>
    );
  }

  const pct =
    mailbox.quota_bytes > 0
      ? Math.min(100, Math.round((mailbox.used_bytes / mailbox.quota_bytes) * 100))
      : 0;

  return (
    <Box>
      <HStack justify="space-between" mb={3}>
        <HStack spacing={3}>
          <Button variant="outline" onClick={() => navigate("/admin/mailboxes")}>
            {t("common.back")}
          </Button>
          <Heading size="lg">{mailbox.address}</Heading>
          <Badge colorScheme={typeColorMap[mailbox.type] ?? "gray"} fontSize="xs">
            {t(`mailboxes.${mailbox.type}`)}
          </Badge>
          <Badge colorScheme={mailbox.is_active ? "green" : "gray"} fontSize="xs">
            {mailbox.is_active ? t("mailboxes.active") : t("mailboxes.inactive")}
          </Badge>
        </HStack>
      </HStack>

      <Tabs variant="enclosed" size="sm">
        <TabList>
          <Tab>{t("admin.mailboxes.tabOverview")}</Tab>
          <Tab>{t("mailboxes.delegation")}</Tab>
        </TabList>
        <TabPanels>
          {/* Overview Tab */}
          <TabPanel>
            <Box bg="white" p={4} borderRadius="md" boxShadow="sm">
              <VStack align="stretch" spacing={4}>
                {/* Counters */}
                <HStack spacing={8}>
                  <VStack align="start" spacing={0}>
                    <Text fontSize="xs" color="gray.500">
                      {t("mailboxes.type")}
                    </Text>
                    <Badge colorScheme={typeColorMap[mailbox.type] ?? "gray"}>
                      {t(`mailboxes.${mailbox.type}`)}
                    </Badge>
                  </VStack>
                  <VStack align="start" spacing={0}>
                    <Text fontSize="xs" color="gray.500">
                      {t("mailboxes.owner")}
                    </Text>
                    <Text fontSize="sm">{mailbox.owner_email ?? "---"}</Text>
                  </VStack>
                  <VStack align="start" spacing={0}>
                    <Text fontSize="xs" color="gray.500">
                      {t("mailboxes.domain")}
                    </Text>
                    <Text fontSize="sm">{mailbox.domain_name}</Text>
                  </VStack>
                  <VStack align="start" spacing={0}>
                    <Text fontSize="xs" color="gray.500">
                      {t("admin.mailboxes.usedSpace")}
                    </Text>
                    <Text fontSize="sm" fontWeight="semibold">
                      {formatBytes(mailbox.used_bytes)}
                    </Text>
                  </VStack>
                </HStack>

                {/* Quota bar */}
                {mailbox.quota_bytes > 0 && (
                  <Box>
                    <Text fontSize="xs" color="gray.500" mb={1}>
                      {t("mailboxes.quota")}
                    </Text>
                    <Progress
                      value={pct}
                      size="sm"
                      colorScheme={pct > 90 ? "red" : pct > 70 ? "yellow" : "green"}
                      borderRadius="full"
                    />
                    <Text fontSize="2xs" color="gray.500" mt={0.5}>
                      {formatBytes(mailbox.used_bytes)} / {formatBytes(mailbox.quota_bytes)} ({pct}
                      %)
                    </Text>
                  </Box>
                )}

                <Divider />

                {/* Edit quota */}
                <FormControl maxW="300px">
                  <FormLabel>
                    {t("mailboxes.quotaBytes")} (0 = {t("mailboxes.unlimited")})
                  </FormLabel>
                  <NumberInput
                    value={editQuota || String(mailbox.quota_bytes)}
                    onChange={setEditQuota}
                    min={0}
                  >
                    <NumberInputField />
                    <NumberInputStepper>
                      <NumberIncrementStepper />
                      <NumberDecrementStepper />
                    </NumberInputStepper>
                  </NumberInput>
                </FormControl>

                <HStack spacing={2}>
                  <Button
                    colorScheme="brand"
                    onClick={handleUpdateQuota}
                    isLoading={updateMailbox.isPending}
                  >
                    {t("common.save")}
                  </Button>
                  <Button
                    colorScheme={mailbox.is_active ? "red" : "green"}
                    variant="outline"
                    onClick={handleToggleActive}
                  >
                    {mailbox.is_active ? t("mailboxes.deactivate") : t("mailboxes.activate")}
                  </Button>
                  {mailbox.type === "shared" && (
                    <Button
                      colorScheme="red"
                      onClick={handleDelete}
                      isLoading={deleteMailbox.isPending}
                    >
                      {t("common.delete")}
                    </Button>
                  )}
                </HStack>
              </VStack>
            </Box>
          </TabPanel>

          {/* Delegation Tab */}
          <TabPanel>
            <Box bg="white" p={4} borderRadius="md" boxShadow="sm">
              <VStack align="stretch" spacing={4}>
                {delegatesLoading && <Spinner size="sm" />}
                {delegates?.length === 0 && (
                  <Text color="gray.500" fontSize="sm">
                    {t("mailboxes.noDelegates")}
                  </Text>
                )}
                {delegates?.map((delegate) => (
                  <HStack
                    key={delegate.user_id}
                    p={2}
                    borderWidth="1px"
                    borderRadius="md"
                    justify="space-between"
                  >
                    <VStack align="start" spacing={0}>
                      <Text fontSize="sm" fontWeight="medium">
                        {delegate.user_email}
                      </Text>
                      <HStack spacing={0.5}>
                        {delegate.permissions.map((perm) => (
                          <Badge key={perm} fontSize="2xs" colorScheme="teal">
                            {perm}
                          </Badge>
                        ))}
                      </HStack>
                    </VStack>
                    <Button
                      variant="dense"
                      colorScheme="red"
                      onClick={() => handleRevokeDelegate(delegate.user_id)}
                      isLoading={revokeDelegate.isPending}
                    >
                      {t("mailboxes.revokeDelegate")}
                    </Button>
                  </HStack>
                ))}

                <Divider />

                <Heading size="sm">{t("mailboxes.grantDelegate")}</Heading>
                <FormControl maxW="300px">
                  <FormLabel>{t("mailboxes.userId")}</FormLabel>
                  <Input
                    value={userId}
                    onChange={(e) => setUserId(e.target.value)}
                    placeholder={t("mailboxes.userIdPlaceholder")}
                  />
                </FormControl>
                <FormControl>
                  <FormLabel>{t("mailboxes.permissions")}</FormLabel>
                  <CheckboxGroup
                    value={permissions}
                    onChange={(val) => setPermissions(val as string[])}
                  >
                    <HStack spacing={3}>
                      {MAIL_PERMISSIONS.map((perm) => (
                        <Checkbox key={perm} value={perm} size="sm">
                          {perm}
                        </Checkbox>
                      ))}
                    </HStack>
                  </CheckboxGroup>
                </FormControl>
                <Button
                  colorScheme="brand"
                  onClick={handleGrantDelegate}
                  isLoading={grantDelegate.isPending}
                  isDisabled={!userId || permissions.length === 0}
                  alignSelf="flex-start"
                >
                  {t("mailboxes.grantDelegate")}
                </Button>
              </VStack>
            </Box>
          </TabPanel>
        </TabPanels>
      </Tabs>
    </Box>
  );
}
