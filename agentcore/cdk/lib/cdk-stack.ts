
import {
  AgentCoreApplication,
  type AgentCoreApplicationProps,
} from '@aws/agentcore-cdk';

import {
  Stack,
  type StackProps,
} from 'aws-cdk-lib';

import * as iam from 'aws-cdk-lib/aws-iam';

import { Construct } from 'constructs';

export interface AgentCoreStackProps extends StackProps {
  application: AgentCoreApplicationProps;
}

export class AgentCoreStack extends Stack {
  public readonly application: AgentCoreApplication;

  constructor(
    scope: Construct,
    id: string,
    props: AgentCoreStackProps,
  ) {
    super(scope, id, props);

    this.application = new AgentCoreApplication(
      this,
      'Application',
      props.application,
    );

    // Permission 1: Apply Bedrock Guardrail
    this.application.runtime('agent').addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['bedrock:ApplyGuardrail'],
        resources: [
          // Custom guardrail
          'arn:aws:bedrock:ap-southeast-2:480749289257:guardrail/gn3ctfl54vpd',

          // APAC guardrail profiles
          'arn:aws:bedrock:ap-south-1:480749289257:guardrail-profile/apac.guardrail.v1:0',
          'arn:aws:bedrock:ap-northeast-3:480749289257:guardrail-profile/apac.guardrail.v1:0',
          'arn:aws:bedrock:ap-northeast-2:480749289257:guardrail-profile/apac.guardrail.v1:0',
          'arn:aws:bedrock:ap-southeast-1:480749289257:guardrail-profile/apac.guardrail.v1:0',
          'arn:aws:bedrock:ap-southeast-2:480749289257:guardrail-profile/apac.guardrail.v1:0',
          'arn:aws:bedrock:ap-northeast-1:480749289257:guardrail-profile/apac.guardrail.v1:0',
        ],
      }),
    );

    // Permission 2: Retrieve Bedrock Prompts
    this.application.runtime('agent').addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['bedrock:GetPrompt'],
        resources: [
          // Router prompt
          'arn:aws:bedrock:ap-southeast-2:480749289257:prompt/B7ZA0UQGT7:3',

          // Orders specialist prompt
          'arn:aws:bedrock:ap-southeast-2:480749289257:prompt/CG73BWOORI:1',

          // Product specialist prompt
          'arn:aws:bedrock:ap-southeast-2:480749289257:prompt/IBDZWP5F8E:1',
        ],
      }),
    );

    // Permission 3: Use AgentCore Code Interpreter
    this.application.runtime('agent').addToRolePolicy(
      new iam.PolicyStatement({
        actions: [
          'bedrock-agentcore:StartCodeInterpreterSession',
          'bedrock-agentcore:StopCodeInterpreterSession',
          'bedrock-agentcore:GetCodeInterpreterSession',
          'bedrock-agentcore:ListCodeInterpreterSessions',
          'bedrock-agentcore:InvokeCodeInterpreter',
        ],
        resources: [
          'arn:aws:bedrock-agentcore:ap-southeast-2:aws:code-interpreter/*',
          'arn:aws:bedrock-agentcore:ap-southeast-2:480749289257:code-interpreter/*',
        ],
      }),
    );
  }
}
