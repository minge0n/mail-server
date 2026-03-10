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
  Modal,
  ModalBody,
  ModalContent,
  ModalFooter,
  ModalHeader,
  ModalOverlay,
  Select,
  Spinner,
  Switch,
  Table,
  Tbody,
  Td,
  Text,
  Textarea,
  Th,
  Thead,
  Tooltip,
  Tr,
  useDisclosure,
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  type DnsRecordStatus,
  type Domain,
  type DomainDnsOverridePayload,
  useCreateDomain,
  useDeleteCatchAll,
  useDeleteDnsOverrides,
  useDnsGuide,
  useDnsOverrides,
  useDomainRouting,
  useDomains,
  useSetCatchAll,
  useUpdateDomainRouting,
  useUpsertDnsOverrides,
} from "@/api/hooks/useDomains";
import { useMailboxes } from "@/api/hooks/useMailboxes";
import { semanticTokens } from "@/styles/themes.css";

function DnsStatusIcon({ verified, label }: { verified: boolean; label: string }) {
  return (
    <Tooltip label={label}>
      <Badge colorScheme={verified ? "green" : "red"} variant="subtle" fontSize="xs" px={1}>
        {label}
      </Badge>
    </Tooltip>
  );
}

export default function Domains() {
  const { t } = useTranslation();
  const toast = useToast();
  const { data: domains, isLoading, isError } = useDomains();
  const createDomain = useCreateDomain();
  const setCatchAll = useSetCatchAll();
  const deleteCatchAll = useDeleteCatchAll();

  const { isOpen: isAddOpen, onOpen: onAddOpen, onClose: onAddClose } = useDisclosure();
  const { isOpen: isDnsOpen, onOpen: onDnsOpen, onClose: onDnsClose } = useDisclosure();
  const {
    isOpen: isCatchAllOpen,
    onOpen: onCatchAllOpen,
    onClose: onCatchAllClose,
  } = useDisclosure();
  const { isOpen: isRoutingOpen, onOpen: onRoutingOpen, onClose: onRoutingClose } = useDisclosure();
  const {
    isOpen: isOverridesOpen,
    onOpen: onOverridesOpen,
    onClose: onOverridesClose,
  } = useDisclosure();

  const [newDomain, setNewDomain] = useState("");
  const [selectedDomain, setSelectedDomain] = useState<Domain | null>(null);
  const [catchAllAddress, setCatchAllAddress] = useState("");
  const [routingPostmasterMailboxId, setRoutingPostmasterMailboxId] = useState("");
  const [routingAbuseMailboxId, setRoutingAbuseMailboxId] = useState("");
  const [routingCatchAllMailboxId, setRoutingCatchAllMailboxId] = useState("");
  const [dnsOverrideForm, setDnsOverrideForm] = useState<DomainDnsOverridePayload>({
    dkim_record_type: null,
    dkim_cname_target: null,
    spf_extra_includes: null,
    dmarc_policy: null,
    dmarc_sp: null,
    dmarc_pct: null,
    dmarc_rua: null,
    dmarc_ruf: null,
    dmarc_adkim: null,
    dmarc_aspf: null,
    dmarc_fo: null,
    dmarc_rf: null,
    dmarc_ri: null,
    mta_sts_mode: null,
    tls_rpt_rua: null,
    raw_spf: null,
    raw_dkim: null,
    raw_dmarc: null,
    raw_mta_sts: null,
    raw_tls_rpt: null,
    use_global_defaults: false,
  });
  const { data: dnsGuide, isLoading: dnsGuideLoading } = useDnsGuide(selectedDomain?.id ?? "");
  const { data: routingData } = useDomainRouting(selectedDomain?.id ?? "");
  const { data: dnsOverridesData } = useDnsOverrides(selectedDomain?.id ?? "");
  const updateDomainRouting = useUpdateDomainRouting();
  const upsertDnsOverrides = useUpsertDnsOverrides();
  const deleteDnsOverrides = useDeleteDnsOverrides();
  const { data: domainMailboxes } = useMailboxes({
    domain_id: selectedDomain?.id ?? "",
    page_size: 200,
  });

  const handleCreate = () => {
    createDomain.mutate(
      { name: newDomain },
      {
        onSuccess: () => {
          toast({
            title: t("domains.created"),
            status: "success",
            duration: 3000,
          });
          setNewDomain("");
          onAddClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const openDnsGuide = (domain: Domain) => {
    setSelectedDomain(domain);
    onDnsOpen();
  };

  const dnsStatusColorMap: Record<DnsRecordStatus, string> = {
    ok: "green",
    missing: "red",
    mismatch: "orange",
    misconfigured: "yellow",
  };

  const dnsGuideStatusLabelMap: Record<DnsRecordStatus, string> = {
    ok: t("dnsGuide.status.ok"),
    missing: t("dnsGuide.status.missing"),
    mismatch: t("dnsGuide.status.mismatch"),
    misconfigured: t("dnsGuide.status.misconfigured"),
  };

  useEffect(() => {
    if (routingData === undefined) {
      return;
    }

    setRoutingPostmasterMailboxId(routingData.postmaster_mailbox_id ?? "");
    setRoutingAbuseMailboxId(routingData.abuse_mailbox_id ?? "");
    setRoutingCatchAllMailboxId(routingData.catch_all_mailbox_id ?? "");
  }, [routingData]);

  useEffect(() => {
    if (dnsOverridesData === undefined) {
      return;
    }

    if (dnsOverridesData === null) {
      setDnsOverrideForm({
        dkim_record_type: null,
        dkim_cname_target: null,
        spf_extra_includes: null,
        dmarc_policy: null,
        dmarc_sp: null,
        dmarc_pct: null,
        dmarc_rua: null,
        dmarc_ruf: null,
        dmarc_adkim: null,
        dmarc_aspf: null,
        dmarc_fo: null,
        dmarc_rf: null,
        dmarc_ri: null,
        mta_sts_mode: null,
        tls_rpt_rua: null,
        raw_spf: null,
        raw_dkim: null,
        raw_dmarc: null,
        raw_mta_sts: null,
        raw_tls_rpt: null,
        use_global_defaults: false,
      });

      return;
    }

    setDnsOverrideForm({
      dkim_record_type: dnsOverridesData.dkim_record_type,
      dkim_cname_target: dnsOverridesData.dkim_cname_target,
      spf_extra_includes: dnsOverridesData.spf_extra_includes,
      dmarc_policy: dnsOverridesData.dmarc_policy,
      dmarc_sp: dnsOverridesData.dmarc_sp,
      dmarc_pct: dnsOverridesData.dmarc_pct,
      dmarc_rua: dnsOverridesData.dmarc_rua,
      dmarc_ruf: dnsOverridesData.dmarc_ruf,
      dmarc_adkim: dnsOverridesData.dmarc_adkim,
      dmarc_aspf: dnsOverridesData.dmarc_aspf,
      dmarc_fo: dnsOverridesData.dmarc_fo,
      dmarc_rf: dnsOverridesData.dmarc_rf,
      dmarc_ri: dnsOverridesData.dmarc_ri,
      mta_sts_mode: dnsOverridesData.mta_sts_mode,
      tls_rpt_rua: dnsOverridesData.tls_rpt_rua,
      raw_spf: dnsOverridesData.raw_spf,
      raw_dkim: dnsOverridesData.raw_dkim,
      raw_dmarc: dnsOverridesData.raw_dmarc,
      raw_mta_sts: dnsOverridesData.raw_mta_sts,
      raw_tls_rpt: dnsOverridesData.raw_tls_rpt,
      use_global_defaults: dnsOverridesData.use_global_defaults,
    });
  }, [dnsOverridesData]);

  const setNullableField = (field: keyof DomainDnsOverridePayload, value: string) => {
    setDnsOverrideForm((current) => ({
      ...current,
      [field]: value === "" ? null : value,
    }));
  };

  const setNullableNumberField = (field: keyof DomainDnsOverridePayload, value: string) => {
    setDnsOverrideForm((current) => ({
      ...current,
      [field]: value === "" ? null : Number(value),
    }));
  };

  const openCatchAll = (domain: Domain) => {
    setSelectedDomain(domain);
    setCatchAllAddress(domain.catch_all_address ?? "");
    onCatchAllOpen();
  };

  const openRouting = (domain: Domain) => {
    setSelectedDomain(domain);
    onRoutingOpen();
  };

  const openDnsOverrides = (domain: Domain) => {
    setSelectedDomain(domain);
    onOverridesOpen();
  };

  const handleSetCatchAll = () => {
    if (!selectedDomain) return;
    setCatchAll.mutate(
      { domainId: selectedDomain.id, address: catchAllAddress },
      {
        onSuccess: () => {
          toast({
            title: t("domains.catchAllSaved"),
            status: "success",
            duration: 3000,
          });
          onCatchAllClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const handleDeleteCatchAll = () => {
    if (!selectedDomain) return;
    deleteCatchAll.mutate(selectedDomain.id, {
      onSuccess: () => {
        toast({
          title: t("domains.catchAllRemoved"),
          status: "success",
          duration: 3000,
        });
        onCatchAllClose();
      },
    });
  };

  const handleSaveRouting = () => {
    if (selectedDomain === null) {
      return;
    }

    updateDomainRouting.mutate(
      {
        domainId: selectedDomain.id,
        payload: {
          postmaster_mailbox_id:
            routingPostmasterMailboxId === "" ? null : routingPostmasterMailboxId,
          abuse_mailbox_id: routingAbuseMailboxId === "" ? null : routingAbuseMailboxId,
          catch_all_mailbox_id: routingCatchAllMailboxId === "" ? null : routingCatchAllMailboxId,
        },
      },
      {
        onSuccess: () => {
          toast({
            title: t("domains.routingSaved"),
            status: "success",
            duration: 3000,
          });
          onRoutingClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const handleSaveDnsOverrides = () => {
    if (selectedDomain === null) {
      return;
    }

    upsertDnsOverrides.mutate(
      {
        domainId: selectedDomain.id,
        payload: dnsOverrideForm,
      },
      {
        onSuccess: () => {
          toast({
            title: t("domains.dnsOverridesSaved"),
            status: "success",
            duration: 3000,
          });
          onOverridesClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const handleResetDnsOverrides = () => {
    if (selectedDomain === null) {
      return;
    }

    deleteDnsOverrides.mutate(selectedDomain.id, {
      onSuccess: () => {
        toast({
          title: t("domains.dnsOverridesDeleted"),
          status: "success",
          duration: 3000,
        });
        onOverridesClose();
      },
      onError: () => {
        toast({ title: t("common.error"), status: "error", duration: 3000 });
      },
    });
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
        <Heading size="lg">{t("domains.title")}</Heading>
        <Button colorScheme="brand" onClick={onAddOpen}>
          {t("domains.add")}
        </Button>
      </HStack>

      <Box
        bg={semanticTokens.color.bg.surface}
        borderRadius="lg"
        boxShadow="sm"
        overflowX="auto"
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
      >
        <Table>
          <Thead>
            <Tr>
              <Th>{t("domains.name")}</Th>
              <Th>{t("domains.dns")}</Th>
              <Th>{t("domains.catchAll")}</Th>
              <Th>{t("domains.status")}</Th>
              <Th>{t("domains.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {domains?.map((domain) => (
              <Tr key={domain.id}>
                <Td fontWeight="medium">{domain.name}</Td>
                <Td>
                  <HStack spacing={1}>
                    <DnsStatusIcon verified={domain.mx_verified} label="MX" />
                    <DnsStatusIcon verified={domain.spf_verified} label="SPF" />
                    <DnsStatusIcon verified={domain.dkim_verified} label="DKIM" />
                    <DnsStatusIcon verified={domain.dmarc_verified} label="DMARC" />
                  </HStack>
                </Td>
                <Td>
                  {domain.catch_all_address ? (
                    <Code fontSize="sm">{domain.catch_all_address}</Code>
                  ) : (
                    <Text fontSize="sm" color={semanticTokens.color.text.muted}>
                      {t("domains.noCatchAll")}
                    </Text>
                  )}
                </Td>
                <Td>
                  <Badge colorScheme={domain.is_active ? "green" : "gray"}>
                    {domain.is_active ? t("domains.active") : t("domains.inactive")}
                  </Badge>
                </Td>
                <Td>
                  <HStack spacing={2}>
                    <Button
                      size="xs"
                      colorScheme="blue"
                      variant="outline"
                      onClick={() => openDnsGuide(domain)}
                    >
                      {t("domains.openDnsGuide")}
                    </Button>
                    <Button size="xs" variant="outline" onClick={() => openRouting(domain)}>
                      {t("domains.routing")}
                    </Button>
                    <Button size="xs" variant="outline" onClick={() => openDnsOverrides(domain)}>
                      {t("domains.dnsOverrides")}
                    </Button>
                    <Button size="xs" variant="outline" onClick={() => openCatchAll(domain)}>
                      {t("domains.catchAll")}
                    </Button>
                  </HStack>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

      <Modal isOpen={isAddOpen} onClose={onAddClose} isCentered>
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("domains.add")}</ModalHeader>
          <ModalBody>
            <FormControl>
              <FormLabel>{t("domains.name")}</FormLabel>
              <Input
                value={newDomain}
                onChange={(e) => setNewDomain(e.target.value)}
                placeholder="example.com"
              />
            </FormControl>
          </ModalBody>
          <ModalFooter>
            <Button mr={3} onClick={onAddClose}>
              {t("common.cancel")}
            </Button>
            <Button
              colorScheme="brand"
              onClick={handleCreate}
              isLoading={createDomain.isPending}
              isDisabled={!newDomain}
            >
              {t("common.create")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      <Modal isOpen={isDnsOpen} onClose={onDnsClose} size="lg">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>
            {t("domains.dnsGuideTitle")} — {selectedDomain?.name}
          </ModalHeader>
          <ModalBody>
            {dnsGuideLoading ? (
              <Center py={8}>
                <Spinner size="lg" />
              </Center>
            ) : dnsGuide === undefined || dnsGuide.records.length === 0 ? (
              <Alert status="warning" borderRadius="md">
                <AlertIcon />
                {t("domains.dnsGuideEmpty")}
              </Alert>
            ) : (
              <VStack align="stretch" spacing={3}>
                <Text color={semanticTokens.color.text.muted} fontSize="sm">
                  {t("domains.dnsGuideDescription")}
                </Text>
                {dnsGuide.records.map((record) => (
                  <Box
                    key={`${record.type}-${record.host}`}
                    p={4}
                    borderWidth="1px"
                    borderRadius="md"
                    borderColor={semanticTokens.color.border.subtle}
                    bg={semanticTokens.color.bg.surface}
                  >
                    <HStack justify="space-between" align="start" mb={2}>
                      <VStack align="start" spacing={1}>
                        <HStack spacing={2}>
                          <Badge colorScheme="blue">{record.type}</Badge>
                          {record.raw_override ? (
                            <Badge colorScheme="purple" variant="subtle">
                              {t("domains.dnsGuideRawBadge")}
                            </Badge>
                          ) : null}
                        </HStack>
                        <Text fontSize="sm" fontWeight="semibold">
                          {record.host}
                        </Text>
                      </VStack>
                      <Badge colorScheme={dnsStatusColorMap[record.status]} variant="subtle">
                        {dnsGuideStatusLabelMap[record.status]}
                      </Badge>
                    </HStack>
                    <VStack align="stretch" spacing={2}>
                      <Box>
                        <Text fontSize="xs" color={semanticTokens.color.text.muted} mb={1}>
                          {t("dnsGuide.expected")}
                        </Text>
                        <Code
                          display="block"
                          fontSize="xs"
                          whiteSpace="pre-wrap"
                          wordBreak="break-all"
                        >
                          {record.expected}
                        </Code>
                      </Box>
                      <Box>
                        <Text fontSize="xs" color={semanticTokens.color.text.muted} mb={1}>
                          {t("dnsGuide.current")}
                        </Text>
                        <Code
                          display="block"
                          fontSize="xs"
                          whiteSpace="pre-wrap"
                          wordBreak="break-all"
                        >
                          {record.current ?? "-"}
                        </Code>
                      </Box>
                    </VStack>
                  </Box>
                ))}
              </VStack>
            )}
          </ModalBody>
          <ModalFooter>
            <Button onClick={onDnsClose}>{t("common.close")}</Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      <Modal isOpen={isCatchAllOpen} onClose={onCatchAllClose} isCentered>
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>
            {t("domains.catchAll")} — {selectedDomain?.name}
          </ModalHeader>
          <ModalBody>
            <FormControl>
              <FormLabel>{t("domains.catchAllAddress")}</FormLabel>
              <Input
                value={catchAllAddress}
                onChange={(e) => setCatchAllAddress(e.target.value)}
                placeholder="catchall@example.com"
              />
            </FormControl>
          </ModalBody>
          <ModalFooter>
            <HStack spacing={2}>
              {selectedDomain?.catch_all_address && (
                <Button
                  colorScheme="red"
                  variant="outline"
                  onClick={handleDeleteCatchAll}
                  isLoading={deleteCatchAll.isPending}
                >
                  {t("common.delete")}
                </Button>
              )}
              <Button onClick={onCatchAllClose}>{t("common.cancel")}</Button>
              <Button
                colorScheme="brand"
                onClick={handleSetCatchAll}
                isLoading={setCatchAll.isPending}
                isDisabled={!catchAllAddress}
              >
                {t("common.save")}
              </Button>
            </HStack>
          </ModalFooter>
        </ModalContent>
      </Modal>

      <Modal isOpen={isRoutingOpen} onClose={onRoutingClose} size="lg">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>
            {t("domains.routing")} — {selectedDomain?.name}
          </ModalHeader>
          <ModalBody>
            <VStack align="stretch" spacing={4}>
              <Text fontSize="sm" color={semanticTokens.color.text.muted}>
                {t("domains.routingIntro")}
              </Text>
              <FormControl>
                <FormLabel>{t("domains.routingPostmaster")}</FormLabel>
                <Select
                  placeholder={t("domains.routingSelectMailbox")}
                  value={routingPostmasterMailboxId}
                  onChange={(e) => setRoutingPostmasterMailboxId(e.target.value)}
                >
                  {domainMailboxes?.items.map((mailbox) => (
                    <option key={mailbox.id} value={mailbox.id}>
                      {mailbox.address}
                    </option>
                  ))}
                </Select>
                <Text mt={1} fontSize="xs" color={semanticTokens.color.text.muted}>
                  {t("domains.routingPostmasterHelp")}
                </Text>
              </FormControl>
              <FormControl>
                <FormLabel>{t("domains.routingAbuse")}</FormLabel>
                <Select
                  placeholder={t("domains.routingSelectMailbox")}
                  value={routingAbuseMailboxId}
                  onChange={(e) => setRoutingAbuseMailboxId(e.target.value)}
                >
                  {domainMailboxes?.items.map((mailbox) => (
                    <option key={mailbox.id} value={mailbox.id}>
                      {mailbox.address}
                    </option>
                  ))}
                </Select>
                <Text mt={1} fontSize="xs" color={semanticTokens.color.text.muted}>
                  {t("domains.routingAbuseHelp")}
                </Text>
              </FormControl>
              <FormControl>
                <FormLabel>{t("domains.routingCatchAll")}</FormLabel>
                <Select
                  placeholder={t("domains.routingSelectMailbox")}
                  value={routingCatchAllMailboxId}
                  onChange={(e) => setRoutingCatchAllMailboxId(e.target.value)}
                >
                  {domainMailboxes?.items.map((mailbox) => (
                    <option key={mailbox.id} value={mailbox.id}>
                      {mailbox.address}
                    </option>
                  ))}
                </Select>
                <Text mt={1} fontSize="xs" color={semanticTokens.color.text.muted}>
                  {t("domains.routingCatchAllHelp")}
                </Text>
              </FormControl>
            </VStack>
          </ModalBody>
          <ModalFooter>
            <Button mr={3} onClick={onRoutingClose}>
              {t("common.cancel")}
            </Button>
            <Button
              colorScheme="brand"
              onClick={handleSaveRouting}
              isLoading={updateDomainRouting.isPending}
            >
              {t("common.save")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      <Modal isOpen={isOverridesOpen} onClose={onOverridesClose} size="xl">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>
            {t("domains.dnsOverrides")} — {selectedDomain?.name}
          </ModalHeader>
          <ModalBody>
            <VStack align="stretch" spacing={5}>
              <Text fontSize="sm" color={semanticTokens.color.text.muted}>
                {t("domains.dnsOverridesIntro")}
              </Text>

              <FormControl display="flex" alignItems="center" gap={3}>
                <FormLabel mb={0}>{t("domains.useGlobalDefaults")}</FormLabel>
                <Switch
                  isChecked={dnsOverrideForm.use_global_defaults ?? false}
                  onChange={(e) => {
                    setDnsOverrideForm((current) => ({
                      ...current,
                      use_global_defaults: e.target.checked,
                    }));
                  }}
                />
              </FormControl>

              <Divider />

              <FormControl>
                <FormLabel>{t("settings.dkimRecordType")}</FormLabel>
                <Select
                  placeholder={t("domains.globalDefault")}
                  value={dnsOverrideForm.dkim_record_type ?? ""}
                  onChange={(e) => setNullableField("dkim_record_type", e.target.value)}
                >
                  <option value="cname">{t("settings.dkimCname")}</option>
                  <option value="txt">{t("settings.dkimTxt")}</option>
                </Select>
              </FormControl>

              <FormControl>
                <FormLabel>{t("domains.dkimCnameTarget")}</FormLabel>
                <Input
                  value={dnsOverrideForm.dkim_cname_target ?? ""}
                  onChange={(e) => setNullableField("dkim_cname_target", e.target.value)}
                />
              </FormControl>

              <FormControl>
                <FormLabel>{t("settings.spfExtraIncludes")}</FormLabel>
                <Input
                  value={dnsOverrideForm.spf_extra_includes ?? ""}
                  onChange={(e) => setNullableField("spf_extra_includes", e.target.value)}
                />
              </FormControl>

              <Divider />

              <FormControl>
                <FormLabel>{t("settings.dmarcPolicy")}</FormLabel>
                <Select
                  placeholder={t("domains.globalDefault")}
                  value={dnsOverrideForm.dmarc_policy ?? ""}
                  onChange={(e) => setNullableField("dmarc_policy", e.target.value)}
                >
                  <option value="none">{t("settings.dmarcPolicyNone")}</option>
                  <option value="quarantine">{t("settings.dmarcPolicyQuarantine")}</option>
                  <option value="reject">{t("settings.dmarcPolicyReject")}</option>
                </Select>
              </FormControl>

              <FormControl>
                <FormLabel>{t("settings.dmarcSp")}</FormLabel>
                <Select
                  placeholder={t("domains.globalDefault")}
                  value={dnsOverrideForm.dmarc_sp ?? ""}
                  onChange={(e) => setNullableField("dmarc_sp", e.target.value)}
                >
                  <option value="none">{t("settings.dmarcPolicyNone")}</option>
                  <option value="quarantine">{t("settings.dmarcPolicyQuarantine")}</option>
                  <option value="reject">{t("settings.dmarcPolicyReject")}</option>
                </Select>
              </FormControl>

              <FormControl>
                <FormLabel>{t("settings.dmarcPct")}</FormLabel>
                <Input
                  type="number"
                  min={0}
                  max={100}
                  value={dnsOverrideForm.dmarc_pct ?? ""}
                  onChange={(e) => setNullableNumberField("dmarc_pct", e.target.value)}
                />
              </FormControl>

              <FormControl>
                <FormLabel>{t("settings.dmarcRua")}</FormLabel>
                <Input
                  value={dnsOverrideForm.dmarc_rua ?? ""}
                  onChange={(e) => setNullableField("dmarc_rua", e.target.value)}
                />
              </FormControl>

              <FormControl>
                <FormLabel>{t("settings.dmarcRuf")}</FormLabel>
                <Input
                  value={dnsOverrideForm.dmarc_ruf ?? ""}
                  onChange={(e) => setNullableField("dmarc_ruf", e.target.value)}
                />
              </FormControl>

              <FormControl>
                <FormLabel>{t("domains.dmarcAdkim")}</FormLabel>
                <Select
                  placeholder={t("domains.globalDefault")}
                  value={dnsOverrideForm.dmarc_adkim ?? ""}
                  onChange={(e) => setNullableField("dmarc_adkim", e.target.value)}
                >
                  <option value="r">{t("domains.dmarcAlignRelaxed")}</option>
                  <option value="s">{t("domains.dmarcAlignStrict")}</option>
                </Select>
              </FormControl>

              <FormControl>
                <FormLabel>{t("domains.dmarcAspf")}</FormLabel>
                <Select
                  placeholder={t("domains.globalDefault")}
                  value={dnsOverrideForm.dmarc_aspf ?? ""}
                  onChange={(e) => setNullableField("dmarc_aspf", e.target.value)}
                >
                  <option value="r">{t("domains.dmarcAlignRelaxed")}</option>
                  <option value="s">{t("domains.dmarcAlignStrict")}</option>
                </Select>
              </FormControl>

              <FormControl>
                <FormLabel>{t("domains.dmarcFo")}</FormLabel>
                <Input
                  value={dnsOverrideForm.dmarc_fo ?? ""}
                  onChange={(e) => setNullableField("dmarc_fo", e.target.value)}
                />
              </FormControl>

              <FormControl>
                <FormLabel>{t("domains.dmarcRf")}</FormLabel>
                <Input
                  value={dnsOverrideForm.dmarc_rf ?? ""}
                  onChange={(e) => setNullableField("dmarc_rf", e.target.value)}
                />
              </FormControl>

              <FormControl>
                <FormLabel>{t("domains.dmarcRi")}</FormLabel>
                <Input
                  type="number"
                  min={0}
                  value={dnsOverrideForm.dmarc_ri ?? ""}
                  onChange={(e) => setNullableNumberField("dmarc_ri", e.target.value)}
                />
              </FormControl>

              <Divider />

              <FormControl>
                <FormLabel>{t("settings.mtaStsMode")}</FormLabel>
                <Select
                  placeholder={t("domains.globalDefault")}
                  value={dnsOverrideForm.mta_sts_mode ?? ""}
                  onChange={(e) => setNullableField("mta_sts_mode", e.target.value)}
                >
                  <option value="testing">{t("settings.mtaStsTesting")}</option>
                  <option value="enforce">{t("settings.mtaStsEnforce")}</option>
                  <option value="none">{t("settings.mtaStsNone")}</option>
                </Select>
              </FormControl>

              <FormControl>
                <FormLabel>{t("settings.tlsRptRua")}</FormLabel>
                <Input
                  value={dnsOverrideForm.tls_rpt_rua ?? ""}
                  onChange={(e) => setNullableField("tls_rpt_rua", e.target.value)}
                />
              </FormControl>

              <Divider />

              <VStack align="stretch" spacing={3}>
                <Heading size="sm">{t("domains.rawOverrides")}</Heading>
                <Text fontSize="sm" color={semanticTokens.color.text.muted}>
                  {t("domains.rawOverridesIntro")}
                </Text>

                <FormControl>
                  <FormLabel>{t("domains.rawSpf")}</FormLabel>
                  <Textarea
                    value={dnsOverrideForm.raw_spf ?? ""}
                    onChange={(e) => setNullableField("raw_spf", e.target.value)}
                  />
                </FormControl>
                {dnsOverrideForm.raw_spf ? (
                  <Alert status="warning" borderRadius="md">
                    <AlertIcon />
                    {t("domains.rawOverrideActive")}
                  </Alert>
                ) : null}

                <FormControl>
                  <FormLabel>{t("domains.rawDkim")}</FormLabel>
                  <Textarea
                    value={dnsOverrideForm.raw_dkim ?? ""}
                    onChange={(e) => setNullableField("raw_dkim", e.target.value)}
                  />
                </FormControl>
                {dnsOverrideForm.raw_dkim ? (
                  <Alert status="warning" borderRadius="md">
                    <AlertIcon />
                    {t("domains.rawOverrideActive")}
                  </Alert>
                ) : null}

                <FormControl>
                  <FormLabel>{t("domains.rawDmarc")}</FormLabel>
                  <Textarea
                    value={dnsOverrideForm.raw_dmarc ?? ""}
                    onChange={(e) => setNullableField("raw_dmarc", e.target.value)}
                  />
                </FormControl>
                {dnsOverrideForm.raw_dmarc ? (
                  <Alert status="warning" borderRadius="md">
                    <AlertIcon />
                    {t("domains.rawOverrideActive")}
                  </Alert>
                ) : null}

                <FormControl>
                  <FormLabel>{t("domains.rawMtaSts")}</FormLabel>
                  <Textarea
                    value={dnsOverrideForm.raw_mta_sts ?? ""}
                    onChange={(e) => setNullableField("raw_mta_sts", e.target.value)}
                  />
                </FormControl>
                {dnsOverrideForm.raw_mta_sts ? (
                  <Alert status="warning" borderRadius="md">
                    <AlertIcon />
                    {t("domains.rawOverrideActive")}
                  </Alert>
                ) : null}

                <FormControl>
                  <FormLabel>{t("domains.rawTlsRpt")}</FormLabel>
                  <Textarea
                    value={dnsOverrideForm.raw_tls_rpt ?? ""}
                    onChange={(e) => setNullableField("raw_tls_rpt", e.target.value)}
                  />
                </FormControl>
                {dnsOverrideForm.raw_tls_rpt ? (
                  <Alert status="warning" borderRadius="md">
                    <AlertIcon />
                    {t("domains.rawOverrideActive")}
                  </Alert>
                ) : null}
              </VStack>
            </VStack>
          </ModalBody>
          <ModalFooter>
            <HStack spacing={2}>
              <Button
                variant="outline"
                colorScheme="red"
                onClick={handleResetDnsOverrides}
                isLoading={deleteDnsOverrides.isPending}
              >
                {t("domains.dnsOverridesReset")}
              </Button>
              <Button onClick={onOverridesClose}>{t("common.cancel")}</Button>
              <Button
                colorScheme="brand"
                onClick={handleSaveDnsOverrides}
                isLoading={upsertDnsOverrides.isPending}
              >
                {t("common.save")}
              </Button>
            </HStack>
          </ModalFooter>
        </ModalContent>
      </Modal>
    </Box>
  );
}
