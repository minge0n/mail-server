import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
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
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tooltip,
  Tr,
  useDisclosure,
  useToast,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { type Domain, useCreateDomain, useDomains, useVerifyDomain } from "@/api/hooks/useDomains";

function DnsStatusBadge({ verified, label }: { verified: boolean; label: string }) {
  return (
    <Tooltip label={`${label}: ${verified ? "OK" : "Not verified"}`}>
      <Badge
        colorScheme={verified ? "green" : "red"}
        variant="subtle"
        fontSize="2xs"
        px={1}
        py={0}
        minW="auto"
      >
        {label}
      </Badge>
    </Tooltip>
  );
}

function dnsScore(d: Domain): number {
  return [d.mx_verified, d.spf_verified, d.dkim_verified, d.dmarc_verified].filter(Boolean).length;
}

export default function DomainList() {
  const { t } = useTranslation();
  const toast = useToast();
  const navigate = useNavigate();
  const { data: domains, isLoading, isError } = useDomains();
  const createDomain = useCreateDomain();
  const verifyDomain = useVerifyDomain();

  const { isOpen, onOpen, onClose } = useDisclosure();
  const [newDomain, setNewDomain] = useState("");
  const [search, setSearch] = useState("");

  const handleCreate = () => {
    createDomain.mutate(
      { name: newDomain },
      {
        onSuccess: () => {
          toast({ title: t("domains.created"), status: "success", duration: 3000 });
          setNewDomain("");
          onClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const handleVerify = (e: React.MouseEvent, domain: Domain) => {
    e.stopPropagation();
    verifyDomain.mutate(domain.id, {
      onError: () => {
        toast({ title: t("common.error"), status: "error", duration: 3000 });
      },
    });
  };

  const filtered = domains?.filter(
    (d) => !search || d.name.toLowerCase().includes(search.toLowerCase()),
  );

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner size="lg" />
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
      <HStack justify="space-between" mb={3}>
        <Heading size="lg">{t("domains.title")}</Heading>
        <Button colorScheme="brand" onClick={onOpen}>
          {t("domains.add")}
        </Button>
      </HStack>

      <Box mb={3}>
        <Input
          placeholder={t("admin.domains.searchPlaceholder")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          maxW="300px"
          bg="white"
        />
      </Box>

      <Box bg="white" borderRadius="md" boxShadow="sm" overflowX="auto">
        <Table>
          <Thead>
            <Tr>
              <Th>{t("domains.name")}</Th>
              <Th>{t("domains.dns")}</Th>
              <Th>{t("admin.domains.dnsScore")}</Th>
              <Th>{t("domains.catchAll")}</Th>
              <Th>{t("domains.status")}</Th>
              <Th>{t("domains.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {filtered?.map((domain) => (
              <Tr
                key={domain.id}
                cursor="pointer"
                _hover={{ bg: "gray.50" }}
                onClick={() => navigate(`/admin/domains/${domain.id}`)}
              >
                <Td fontWeight="medium" fontSize="sm">
                  {domain.name}
                </Td>
                <Td>
                  <HStack spacing={0.5}>
                    <DnsStatusBadge verified={domain.mx_verified} label="MX" />
                    <DnsStatusBadge verified={domain.spf_verified} label="SPF" />
                    <DnsStatusBadge verified={domain.dkim_verified} label="DKIM" />
                    <DnsStatusBadge verified={domain.dmarc_verified} label="DMARC" />
                  </HStack>
                </Td>
                <Td>
                  <Text fontSize="xs" color={dnsScore(domain) === 4 ? "green.600" : "orange.500"}>
                    {dnsScore(domain)}/4
                  </Text>
                </Td>
                <Td>
                  {domain.catch_all_address ? (
                    <Text fontSize="xs" fontFamily="mono">
                      {domain.catch_all_address}
                    </Text>
                  ) : (
                    <Text fontSize="xs" color="gray.400">
                      {t("domains.noCatchAll")}
                    </Text>
                  )}
                </Td>
                <Td>
                  <Badge colorScheme={domain.is_active ? "green" : "gray"} fontSize="2xs">
                    {domain.is_active ? t("domains.active") : t("domains.inactive")}
                  </Badge>
                </Td>
                <Td>
                  <HStack spacing={1}>
                    <Button
                      variant="dense"
                      colorScheme="blue"
                      onClick={(e) => handleVerify(e, domain)}
                      isLoading={verifyDomain.isPending}
                    >
                      {t("domains.verify")}
                    </Button>
                  </HStack>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

      {/* Add Domain Modal */}
      <Modal isOpen={isOpen} onClose={onClose} isCentered size="sm">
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
            <Button mr={2} onClick={onClose}>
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
    </Box>
  );
}
