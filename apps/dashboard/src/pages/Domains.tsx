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
  FormControl,
  FormLabel,
  useToast,
  useDisclosure,
  Modal,
  ModalOverlay,
  ModalContent,
  ModalHeader,
  ModalBody,
  ModalFooter,
  Tooltip,
  Code,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import {
  useDomains,
  useCreateDomain,
  useVerifyDomain,
  useSetCatchAll,
  useDeleteCatchAll,
  type Domain,
} from "@/api/hooks/useDomains";

function DnsStatusIcon({
  verified,
  label,
}: {
  verified: boolean;
  label: string;
}) {
  return (
    <Tooltip label={label}>
      <Badge
        colorScheme={verified ? "green" : "red"}
        variant="subtle"
        fontSize="xs"
        px={1}
      >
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
  const verifyDomain = useVerifyDomain();
  const setCatchAll = useSetCatchAll();
  const deleteCatchAll = useDeleteCatchAll();

  const {
    isOpen: isAddOpen,
    onOpen: onAddOpen,
    onClose: onAddClose,
  } = useDisclosure();
  const {
    isOpen: isDnsOpen,
    onOpen: onDnsOpen,
    onClose: onDnsClose,
  } = useDisclosure();
  const {
    isOpen: isCatchAllOpen,
    onOpen: onCatchAllOpen,
    onClose: onCatchAllClose,
  } = useDisclosure();

  const [newDomain, setNewDomain] = useState("");
  const [selectedDomain, setSelectedDomain] = useState<Domain | null>(null);
  const [catchAllAddress, setCatchAllAddress] = useState("");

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

  const handleVerify = (domain: Domain) => {
    verifyDomain.mutate(domain.id, {
      onSuccess: (result) => {
        setSelectedDomain({ ...domain, ...result });
        onDnsOpen();
      },
      onError: () => {
        toast({ title: t("common.error"), status: "error", duration: 3000 });
      },
    });
  };

  const openCatchAll = (domain: Domain) => {
    setSelectedDomain(domain);
    setCatchAllAddress(domain.catch_all_address ?? "");
    onCatchAllOpen();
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

      <Box bg="white" borderRadius="lg" boxShadow="sm" overflowX="auto">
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
                    <DnsStatusIcon
                      verified={domain.dkim_verified}
                      label="DKIM"
                    />
                    <DnsStatusIcon
                      verified={domain.dmarc_verified}
                      label="DMARC"
                    />
                  </HStack>
                </Td>
                <Td>
                  {domain.catch_all_address ? (
                    <Code fontSize="sm">{domain.catch_all_address}</Code>
                  ) : (
                    <Text fontSize="sm" color="gray.400">
                      {t("domains.noCatchAll")}
                    </Text>
                  )}
                </Td>
                <Td>
                  <Badge colorScheme={domain.is_active ? "green" : "gray"}>
                    {domain.is_active
                      ? t("domains.active")
                      : t("domains.inactive")}
                  </Badge>
                </Td>
                <Td>
                  <HStack spacing={2}>
                    <Button
                      size="xs"
                      colorScheme="blue"
                      variant="outline"
                      onClick={() => handleVerify(domain)}
                      isLoading={verifyDomain.isPending}
                    >
                      {t("domains.verify")}
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => openCatchAll(domain)}
                    >
                      {t("domains.catchAll")}
                    </Button>
                  </HStack>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

      {/* Add Domain Modal */}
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

      {/* DNS Verification Results Modal */}
      <Modal isOpen={isDnsOpen} onClose={onDnsClose} size="lg">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>
            {t("domains.dnsResults")} — {selectedDomain?.name}
          </ModalHeader>
          <ModalBody>
            <VStack align="stretch" spacing={3}>
              {selectedDomain?.dns_records?.map((rec) => (
                <Box
                  key={`${rec.type}-${rec.name}`}
                  p={3}
                  borderWidth="1px"
                  borderRadius="md"
                  bg={rec.verified ? "green.50" : "red.50"}
                >
                  <HStack justify="space-between" mb={1}>
                    <Badge
                      colorScheme={rec.verified ? "green" : "red"}
                    >
                      {rec.type}
                    </Badge>
                    <Badge
                      colorScheme={rec.verified ? "green" : "red"}
                      variant="subtle"
                    >
                      {rec.verified
                        ? t("domains.verified")
                        : t("domains.notVerified")}
                    </Badge>
                  </HStack>
                  <Text fontSize="sm" fontWeight="medium">
                    {rec.name}
                  </Text>
                  <Code fontSize="xs" wordBreak="break-all">
                    {rec.value}
                  </Code>
                </Box>
              ))}
            </VStack>
          </ModalBody>
          <ModalFooter>
            <Button onClick={onDnsClose}>{t("common.close")}</Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      {/* Catch-All Modal */}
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
    </Box>
  );
}
