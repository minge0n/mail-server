import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
  Code,
  Divider,
  FormControl,
  FormLabel,
  Heading,
  HStack,
  Input,
  Select,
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
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";
import {
  useDeleteCatchAll,
  useDomain,
  useSetCatchAll,
  useVerifyDomain,
} from "@/api/hooks/useDomains";
import { useMailboxes } from "@/api/hooks/useMailboxes";

export default function DomainDetail() {
  const { t } = useTranslation();
  const toast = useToast();
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();
  const { data: domain, isLoading, isError } = useDomain(id);
  const verifyDomain = useVerifyDomain();
  const setCatchAll = useSetCatchAll();
  const deleteCatchAll = useDeleteCatchAll();

  const [catchAllAddress, setCatchAllAddress] = useState("");
  const [dnsOverrides, setDnsOverrides] = useState("");
  const [dmarcPolicy, setDmarcPolicy] = useState("none");
  const [dmarcPct, setDmarcPct] = useState("100");
  const [dmarcRua, setDmarcRua] = useState("");
  const [dmarcRuf, setDmarcRuf] = useState("");

  // Load mailboxes for this domain for routing dropdowns
  const { data: mailboxData } = useMailboxes({
    domain_id: id,
    page_size: 100,
  });

  const [postmasterMailbox, setPostmasterMailbox] = useState("");
  const [abuseMailbox, setAbuseMailbox] = useState("");
  const [catchAllMailbox, setCatchAllMailbox] = useState("");

  const handleVerify = () => {
    if (!id) return;
    verifyDomain.mutate(id, {
      onError: () => {
        toast({ title: t("common.error"), status: "error", duration: 3000 });
      },
    });
  };

  const handleSaveCatchAll = () => {
    if (!id) return;
    setCatchAll.mutate(
      { domainId: id, address: catchAllAddress },
      {
        onSuccess: () => {
          toast({ title: t("domains.catchAllSaved"), status: "success", duration: 3000 });
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const handleRemoveCatchAll = () => {
    if (!id) return;
    deleteCatchAll.mutate(id, {
      onSuccess: () => {
        toast({ title: t("domains.catchAllRemoved"), status: "success", duration: 3000 });
      },
    });
  };

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner size="lg" />
      </Center>
    );
  }

  if (isError || !domain) {
    return (
      <Alert status="error" borderRadius="md">
        <AlertIcon />
        {t("common.error")}
      </Alert>
    );
  }

  return (
    <Box>
      <HStack justify="space-between" mb={3}>
        <HStack spacing={3}>
          <Button variant="outline" onClick={() => navigate("/admin/domains")}>
            {t("common.back")}
          </Button>
          <Heading size="lg">{domain.name}</Heading>
          <Badge colorScheme={domain.is_active ? "green" : "gray"} fontSize="xs">
            {domain.is_active ? t("domains.active") : t("domains.inactive")}
          </Badge>
        </HStack>
        <Button colorScheme="blue" onClick={handleVerify} isLoading={verifyDomain.isPending}>
          {t("domains.verify")}
        </Button>
      </HStack>

      <Tabs variant="enclosed" size="sm">
        <TabList>
          <Tab>{t("admin.domains.tabGeneral")}</Tab>
          <Tab>{t("admin.domains.tabDnsGuide")}</Tab>
          <Tab>{t("admin.domains.tabDnsOverrides")}</Tab>
          <Tab>{t("admin.domains.tabRouting")}</Tab>
        </TabList>
        <TabPanels>
          {/* General Tab */}
          <TabPanel>
            <Box bg="white" p={4} borderRadius="md" boxShadow="sm">
              <VStack align="stretch" spacing={4}>
                <HStack spacing={6}>
                  <VStack align="start" spacing={1}>
                    <Text fontSize="xs" color="gray.500" fontWeight="medium">
                      {t("domains.name")}
                    </Text>
                    <Text fontWeight="semibold">{domain.name}</Text>
                  </VStack>
                  <VStack align="start" spacing={1}>
                    <Text fontSize="xs" color="gray.500" fontWeight="medium">
                      {t("admin.domains.createdAt")}
                    </Text>
                    <Text fontSize="sm">{new Date(domain.created_at).toLocaleDateString()}</Text>
                  </VStack>
                </HStack>

                <Divider />

                <Text fontWeight="medium" fontSize="sm">
                  {t("domains.dns")}
                </Text>
                <HStack spacing={2}>
                  {[
                    { key: "mx_verified", label: "MX" },
                    { key: "spf_verified", label: "SPF" },
                    { key: "dkim_verified", label: "DKIM" },
                    { key: "dmarc_verified", label: "DMARC" },
                  ].map(({ key, label }) => (
                    <Badge
                      key={key}
                      colorScheme={domain[key as keyof typeof domain] ? "green" : "red"}
                      variant="subtle"
                      px={2}
                      py={0.5}
                    >
                      {label}:{" "}
                      {domain[key as keyof typeof domain]
                        ? t("domains.verified")
                        : t("domains.notVerified")}
                    </Badge>
                  ))}
                </HStack>

                <Divider />

                <Text fontWeight="medium" fontSize="sm">
                  {t("domains.catchAll")}
                </Text>
                <HStack>
                  <Input
                    value={catchAllAddress || domain.catch_all_address || ""}
                    onChange={(e) => setCatchAllAddress(e.target.value)}
                    placeholder="catchall@example.com"
                    maxW="300px"
                  />
                  <Button
                    colorScheme="brand"
                    onClick={handleSaveCatchAll}
                    isLoading={setCatchAll.isPending}
                    isDisabled={!catchAllAddress}
                  >
                    {t("common.save")}
                  </Button>
                  {domain.catch_all_address && (
                    <Button
                      colorScheme="red"
                      variant="outline"
                      onClick={handleRemoveCatchAll}
                      isLoading={deleteCatchAll.isPending}
                    >
                      {t("common.delete")}
                    </Button>
                  )}
                </HStack>
              </VStack>
            </Box>
          </TabPanel>

          {/* DNS Guide Tab */}
          <TabPanel>
            <Box bg="white" p={4} borderRadius="md" boxShadow="sm">
              <VStack align="stretch" spacing={3}>
                <Text fontSize="sm" color="gray.600" mb={2}>
                  {t("admin.domains.dnsGuideDesc")}
                </Text>
                {domain.dns_records?.length === 0 && (
                  <Text color="gray.500" fontSize="sm">
                    {t("admin.domains.noDnsRecords")}
                  </Text>
                )}
                <Table>
                  <Thead>
                    <Tr>
                      <Th>{t("admin.domains.recordType")}</Th>
                      <Th>{t("admin.domains.recordName")}</Th>
                      <Th>{t("admin.domains.recordValue")}</Th>
                      <Th>{t("domains.status")}</Th>
                    </Tr>
                  </Thead>
                  <Tbody>
                    {domain.dns_records?.map((rec) => (
                      <Tr key={`${rec.type}-${rec.name}`}>
                        <Td>
                          <Badge colorScheme={rec.verified ? "green" : "orange"} fontSize="2xs">
                            {rec.type}
                          </Badge>
                        </Td>
                        <Td>
                          <Code fontSize="xs">{rec.name}</Code>
                        </Td>
                        <Td maxW="400px">
                          <Code fontSize="xs" wordBreak="break-all">
                            {rec.value}
                          </Code>
                        </Td>
                        <Td>
                          <Badge
                            colorScheme={rec.verified ? "green" : "red"}
                            variant="subtle"
                            fontSize="2xs"
                          >
                            {rec.verified ? t("domains.verified") : t("domains.notVerified")}
                          </Badge>
                        </Td>
                      </Tr>
                    ))}
                  </Tbody>
                </Table>
              </VStack>
            </Box>
          </TabPanel>

          {/* DNS Overrides Tab (9D-09) */}
          <TabPanel>
            <Box bg="white" p={4} borderRadius="md" boxShadow="sm">
              <VStack align="stretch" spacing={4}>
                <Heading size="sm">{t("admin.domains.dmarcAdvanced")}</Heading>
                <HStack spacing={4} align="end">
                  <FormControl maxW="150px">
                    <FormLabel>{t("admin.domains.dmarcPolicy")}</FormLabel>
                    <Select value={dmarcPolicy} onChange={(e) => setDmarcPolicy(e.target.value)}>
                      <option value="none">none</option>
                      <option value="quarantine">quarantine</option>
                      <option value="reject">reject</option>
                    </Select>
                  </FormControl>
                  <FormControl maxW="100px">
                    <FormLabel>{t("admin.domains.dmarcPct")}</FormLabel>
                    <Input
                      value={dmarcPct}
                      onChange={(e) => setDmarcPct(e.target.value)}
                      type="number"
                      min={0}
                      max={100}
                    />
                  </FormControl>
                  <FormControl maxW="250px">
                    <FormLabel>{t("admin.domains.dmarcRua")}</FormLabel>
                    <Input
                      value={dmarcRua}
                      onChange={(e) => setDmarcRua(e.target.value)}
                      placeholder="mailto:dmarc@example.com"
                    />
                  </FormControl>
                  <FormControl maxW="250px">
                    <FormLabel>{t("admin.domains.dmarcRuf")}</FormLabel>
                    <Input
                      value={dmarcRuf}
                      onChange={(e) => setDmarcRuf(e.target.value)}
                      placeholder="mailto:forensic@example.com"
                    />
                  </FormControl>
                </HStack>

                <Divider />

                <Heading size="sm">{t("admin.domains.rawOverrides")}</Heading>
                <Text fontSize="xs" color="gray.500">
                  {t("admin.domains.rawOverridesDesc")}
                </Text>
                <Textarea
                  value={dnsOverrides}
                  onChange={(e) => setDnsOverrides(e.target.value)}
                  placeholder={`# One record per line\n_dmarc.example.com TXT "v=DMARC1; p=reject; pct=100;"\nexample.com MX 10 mail.example.com`}
                  fontFamily="mono"
                  fontSize="xs"
                  minH="120px"
                />
                <Button colorScheme="brand" alignSelf="flex-start">
                  {t("common.save")}
                </Button>
              </VStack>
            </Box>
          </TabPanel>

          {/* Routing Tab (9D-09) */}
          <TabPanel>
            <Box bg="white" p={4} borderRadius="md" boxShadow="sm">
              <VStack align="stretch" spacing={4}>
                <Text fontSize="sm" color="gray.600">
                  {t("admin.domains.routingDesc")}
                </Text>

                <FormControl maxW="400px">
                  <FormLabel>{t("admin.domains.postmasterMailbox")}</FormLabel>
                  <Select
                    placeholder={t("admin.domains.selectMailbox")}
                    value={postmasterMailbox}
                    onChange={(e) => setPostmasterMailbox(e.target.value)}
                  >
                    {mailboxData?.items.map((mb) => (
                      <option key={mb.id} value={mb.id}>
                        {mb.address}
                      </option>
                    ))}
                  </Select>
                </FormControl>

                <FormControl maxW="400px">
                  <FormLabel>{t("admin.domains.abuseMailbox")}</FormLabel>
                  <Select
                    placeholder={t("admin.domains.selectMailbox")}
                    value={abuseMailbox}
                    onChange={(e) => setAbuseMailbox(e.target.value)}
                  >
                    {mailboxData?.items.map((mb) => (
                      <option key={mb.id} value={mb.id}>
                        {mb.address}
                      </option>
                    ))}
                  </Select>
                </FormControl>

                <FormControl maxW="400px">
                  <FormLabel>{t("admin.domains.catchAllMailbox")}</FormLabel>
                  <Select
                    placeholder={t("admin.domains.selectMailbox")}
                    value={catchAllMailbox}
                    onChange={(e) => setCatchAllMailbox(e.target.value)}
                  >
                    {mailboxData?.items.map((mb) => (
                      <option key={mb.id} value={mb.id}>
                        {mb.address}
                      </option>
                    ))}
                  </Select>
                </FormControl>

                <Button colorScheme="brand" alignSelf="flex-start">
                  {t("common.save")}
                </Button>
              </VStack>
            </Box>
          </TabPanel>
        </TabPanels>
      </Tabs>
    </Box>
  );
}
