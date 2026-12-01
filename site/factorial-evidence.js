const factorialEvidence = {
  "tickets": 200,
  "routing_run_id": "b14382fedac04314b4ebd60038860f5c",
  "preprocessing_run_id": "59eb3b4f59434f0c953c6fb9fa8ed138",
  "results": [
    {
      "prompt": "A",
      "preprocessing": "original",
      "mix": "usual",
      "errors": 44,
      "total": 200
    },
    {
      "prompt": "A",
      "preprocessing": "original",
      "mix": "performance-heavy",
      "errors": 60,
      "total": 244
    },
    {
      "prompt": "A",
      "preprocessing": "defective",
      "mix": "usual",
      "errors": 63,
      "total": 200
    },
    {
      "prompt": "A",
      "preprocessing": "defective",
      "mix": "performance-heavy",
      "errors": 79,
      "total": 244
    },
    {
      "prompt": "B",
      "preprocessing": "original",
      "mix": "usual",
      "errors": 45,
      "total": 200
    },
    {
      "prompt": "B",
      "preprocessing": "original",
      "mix": "performance-heavy",
      "errors": 59,
      "total": 244
    },
    {
      "prompt": "B",
      "preprocessing": "defective",
      "mix": "usual",
      "errors": 64,
      "total": 200
    },
    {
      "prompt": "B",
      "preprocessing": "defective",
      "mix": "performance-heavy",
      "errors": 78,
      "total": 244
    }
  ],
  "examples": [
    {
      "ticket_id": 61992,
      "message": "Hi, my account got locked on the Payment Gateway after too many login attempts.",
      "simulated_auto_resolved": 1,
      "states": [
        {
          "prompt": "A",
          "preprocessing": "original",
          "extracted_issue_id": "authentication_account_locked",
          "feature_issue_id": "authentication_account_locked",
          "feature_valid": true,
          "recommend_automation": true
        },
        {
          "prompt": "A",
          "preprocessing": "defective",
          "extracted_issue_id": "authentication_account_locked",
          "feature_issue_id": "authentication-account-locked",
          "feature_valid": false,
          "recommend_automation": false
        },
        {
          "prompt": "B",
          "preprocessing": "original",
          "extracted_issue_id": "authentication_account_locked",
          "feature_issue_id": "authentication_account_locked",
          "feature_valid": true,
          "recommend_automation": true
        },
        {
          "prompt": "B",
          "preprocessing": "defective",
          "extracted_issue_id": "authentication_account_locked",
          "feature_issue_id": "authentication-account-locked",
          "feature_valid": false,
          "recommend_automation": false
        }
      ]
    },
    {
      "ticket_id": 1117989,
      "message": "Hi, I\u2019ve been having trouble and need to see your SOC 2 or security documentation\u2014can you send it over?",
      "simulated_auto_resolved": 1,
      "states": [
        {
          "prompt": "A",
          "preprocessing": "original",
          "extracted_issue_id": "security_security_cert_request",
          "feature_issue_id": "security_security_cert_request",
          "feature_valid": true,
          "recommend_automation": true
        },
        {
          "prompt": "A",
          "preprocessing": "defective",
          "extracted_issue_id": "security_security_cert_request",
          "feature_issue_id": "security_security_cert_request",
          "feature_valid": true,
          "recommend_automation": true
        },
        {
          "prompt": "B",
          "preprocessing": "original",
          "extracted_issue_id": "unknown",
          "feature_issue_id": "unknown",
          "feature_valid": false,
          "recommend_automation": false
        },
        {
          "prompt": "B",
          "preprocessing": "defective",
          "extracted_issue_id": "unknown",
          "feature_issue_id": "unknown",
          "feature_valid": false,
          "recommend_automation": false
        }
      ]
    },
    {
      "ticket_id": 56064,
      "message": "Hey, I\u2019m wondering if the response time I\u2019m seeing on the Desktop Client is normal?",
      "simulated_auto_resolved": 1,
      "states": [
        {
          "prompt": "A",
          "preprocessing": "original",
          "extracted_issue_id": "performance_page_load_slow",
          "feature_issue_id": "performance_page_load_slow",
          "feature_valid": true,
          "recommend_automation": false
        },
        {
          "prompt": "A",
          "preprocessing": "defective",
          "extracted_issue_id": "performance_page_load_slow",
          "feature_issue_id": "performance_page_load_slow",
          "feature_valid": true,
          "recommend_automation": false
        },
        {
          "prompt": "B",
          "preprocessing": "original",
          "extracted_issue_id": "performance_perf_baseline_question",
          "feature_issue_id": "performance_perf_baseline_question",
          "feature_valid": true,
          "recommend_automation": true
        },
        {
          "prompt": "B",
          "preprocessing": "defective",
          "extracted_issue_id": "performance_perf_baseline_question",
          "feature_issue_id": "performance_perf_baseline_question",
          "feature_valid": true,
          "recommend_automation": true
        }
      ]
    },
    {
      "ticket_id": 240387,
      "message": "Can you send me your SOC 2 or security documentation?",
      "simulated_auto_resolved": 1,
      "states": [
        {
          "prompt": "A",
          "preprocessing": "original",
          "extracted_issue_id": "security_security_cert_request",
          "feature_issue_id": "security_security_cert_request",
          "feature_valid": true,
          "recommend_automation": true
        },
        {
          "prompt": "A",
          "preprocessing": "defective",
          "extracted_issue_id": "security_security_cert_request",
          "feature_issue_id": "security_security_cert_request",
          "feature_valid": true,
          "recommend_automation": true
        },
        {
          "prompt": "B",
          "preprocessing": "original",
          "extracted_issue_id": "unknown",
          "feature_issue_id": "unknown",
          "feature_valid": false,
          "recommend_automation": false
        },
        {
          "prompt": "B",
          "preprocessing": "defective",
          "extracted_issue_id": "unknown",
          "feature_issue_id": "unknown",
          "feature_valid": false,
          "recommend_automation": false
        }
      ]
    }
  ],
  "preprocessing_impact": {
    "unusable_ids": 49,
    "changed_routes": 23,
    "already_human_review": 26
  }
};
