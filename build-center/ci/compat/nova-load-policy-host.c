/* Stand-ins for the SELinux API in the isolated host test. */
enum {
    SECINITSID_SECURITY = 2,
    SECCLASS_SECURITY = 3,
    SECURITY__LOAD_POLICY = 4,
    TEST_POLICY_SID = 5,
};

static bool policy_load_allowed;

static unsigned int current_sid(void)
{
    return TEST_POLICY_SID;
}

static int ksu_avc_has_perm_compat(unsigned int source, unsigned int target,
                                  unsigned int category, unsigned int action,
                                  void *audit_data)
{
    if (source != TEST_POLICY_SID || target != SECINITSID_SECURITY ||
        category != SECCLASS_SECURITY || action != SECURITY__LOAD_POLICY ||
        audit_data != NULL)
        return -EPERM;
    return policy_load_allowed ? 0 : -EPERM;
}
